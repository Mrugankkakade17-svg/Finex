from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.jobs.evaluate_alerts import DatabaseAlertEventWriter, run_alert_evaluation
from app.schemas.sprint6_ai_alerts import AlertRule
from app.services.alert_service import AlertEvent, AlertService, AlertSignal, condition_matches


def _rule(
    *,
    condition_type: str = "PRICE_THRESHOLD",
    rule_id: str = "rule-1",
    is_active: bool = True,
) -> AlertRule:
    return AlertRule(
        rule_id=rule_id,
        rule_name="Test alert",
        condition_type=condition_type,
        target_symbol_or_goal="AAPL",
        comparison_operator="GTE",
        threshold_value=100,
        cooldown_minutes=60,
        is_active=is_active,
        created_at="2026-01-01T00:00:00Z",
    )


@pytest.mark.parametrize(
    ("value", "operator", "threshold", "expected"),
    [
        (11, "GT", 10, True),
        (10, "GT", 10, False),
        (10, "GTE", 10, True),
        (9, "LT", 10, True),
        (10, "LTE", 10, True),
        (10, "EQ", 10, True),
        (float("nan"), "GT", 0, False),
        (1, "UNKNOWN", 0, False),
    ],
)
def test_condition_matches_comparison_contract(value, operator, threshold, expected):
    assert condition_matches(value, operator, threshold) is expected


def test_same_user_condition_is_written_once_and_other_user_is_isolated():
    seen: set[tuple[str, str]] = set()
    written: list[AlertEvent] = []

    class Writer:
        def insert_once(self, event: AlertEvent) -> bool:
            key = (event.user_id, event.dedupe_key)
            if key in seen:
                return False
            seen.add(key)
            written.append(event)
            return True

    called_for: list[str] = []

    def price(user_id: str, _rule: AlertRule) -> AlertSignal:
        called_for.append(user_id)
        return AlertSignal(101, {"symbol": "AAPL"}, condition_key="AAPL:101")

    service = AlertService(
        sources={"price": price},
        event_writer=Writer(),
        clock=lambda: datetime(2026, 1, 1, tzinfo=timezone.utc),
    )

    assert service.evaluate_rules("user-a", [_rule()])["events_created"] == 1
    assert service.evaluate_rules("user-a", [_rule()])["events_created"] == 0
    assert service.evaluate_rules("user-b", [_rule()])["events_created"] == 1
    assert called_for == ["user-a", "user-a", "user-b"]
    assert len(written) == 2
    assert {event.event_type for event in written} == {"price"}


def test_goal_off_track_uses_goal_service_state_and_emits_goal_event():
    events: list[AlertEvent] = []
    service = AlertService(
        sources={
            "goal": lambda _user, _rule: AlertSignal(
                value=45,
                triggered=True,
                payload={"goal_id": "goal-1", "is_on_track": False},
                condition_key="goal-1:off-track",
            )
        },
        event_writer=type(
            "Writer", (), {"insert_once": lambda _self, e: events.append(e) or True}
        )(),
    )

    result = service.evaluate_rules("user-a", [_rule(condition_type="GOAL_OFF_TRACK")])

    assert result == {
        "rules_seen": 1,
        "signals_matched": 1,
        "events_created": 1,
        "rules_failed": 0,
    }
    assert events[0].event_type == "goal"
    assert events[0].payload["is_on_track"] is False


@pytest.mark.parametrize(
    ("condition_type", "source"),
    [
        ("PRICE_THRESHOLD", "price"),
        ("PCT_CHANGE", "price"),
        ("CONCENTRATION_LIMIT", "drift"),
        ("GOAL_OFF_TRACK", "goal"),
        ("STREAK", "streak"),
    ],
)
def test_rule_types_call_their_service_source(condition_type, source):
    calls: list[str] = []
    sources = {
        name: (
            lambda _user, _rule, name=name: (
                calls.append(name) or AlertSignal(0, {}, triggered=False)
            )
        )
        for name in ("price", "drift", "goal", "streak")
    }
    service = AlertService(
        sources=sources, event_writer=type("Writer", (), {"insert_once": lambda *_: True})()
    )

    service.evaluate_rules("user-a", [_rule(condition_type=condition_type)])

    assert calls == [source]


def test_inactive_rule_is_not_evaluated():
    calls: list[str] = []
    service = AlertService(
        sources={"price": lambda *_: calls.append("called") or AlertSignal(200, {})},
        event_writer=type("Writer", (), {"insert_once": lambda *_: True})(),
    )

    assert service.evaluate_rules("user-a", [_rule(is_active=False)]) == {
        "rules_seen": 1,
        "signals_matched": 0,
        "events_created": 0,
        "rules_failed": 0,
    }
    assert calls == []


def test_source_service_failure_does_not_create_event():
    service = AlertService(
        sources={"price": lambda *_: None},
        event_writer=type(
            "Writer", (), {"insert_once": lambda *_: pytest.fail("unexpected write")}
        )(),
    )
    assert service.evaluate_rules("user-a", [_rule()])["events_created"] == 0


def test_one_source_failure_does_not_block_other_rules():
    events: list[AlertEvent] = []

    class Writer:
        def insert_once(self, event: AlertEvent) -> bool:
            events.append(event)
            return True

    service = AlertService(
        sources={
            "price": lambda *_: (_ for _ in ()).throw(TimeoutError("market unavailable")),
            "goal": lambda *_: AlertSignal(
                50, {"goal_id": "goal-1"}, triggered=True, condition_key="goal-1:off-track"
            ),
        },
        event_writer=Writer(),
    )

    result = service.evaluate_rules(
        "user-a",
        [
            _rule(condition_type="PRICE_THRESHOLD", rule_id="price-rule"),
            _rule(condition_type="GOAL_OFF_TRACK", rule_id="goal-rule"),
        ],
    )

    assert result["rules_failed"] == 1
    assert result["events_created"] == 1
    assert events[0].event_type == "goal"


def test_sqlite_event_writer_enforces_idempotency(tmp_path):
    writer = DatabaseAlertEventWriter.__new__(DatabaseAlertEventWriter)
    writer.settings = SimpleNamespace(
        app_persistence="sqlite", local_db_path=tmp_path / "alerts.sqlite3"
    )
    event = AlertEvent(
        user_id="user-a",
        event_id="event-1",
        rule_id="rule-1",
        dedupe_key="dedupe-1",
        event_type="price",
        payload={"symbol": "AAPL"},
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )

    assert writer.insert_once(event) is True
    assert writer.insert_once(event) is False
    with sqlite3.connect(writer.settings.local_db_path) as connection:
        assert connection.execute("SELECT count(*) FROM alert_events").fetchone()[0] == 1


def test_job_deduplicates_user_ids_and_does_not_seed_demo_rules(monkeypatch):
    from app.repositories.alert_repository import alert_repository

    seen: list[str] = []

    def list_rules(user_id: str, *, seed_if_empty: bool = True) -> list[AlertRule]:
        assert seed_if_empty is False
        seen.append(user_id)
        return []

    monkeypatch.setattr(alert_repository, "list_rules", list_rules)

    result = run_alert_evaluation(
        user_ids=[" user-a ", "user-a", "user-b"],
        sources={},
        event_writer=type("Writer", (), {"insert_once": lambda *_: True})(),
    )

    assert result["users_seen"] == 2
    assert seen == ["user-a", "user-b"]
