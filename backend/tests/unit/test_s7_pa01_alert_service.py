from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.jobs.evaluate_alerts import DatabaseAlertEventWriter, run_alert_evaluation
from app.repositories.alert_repository import AlertRepository
from app.schemas.sprint6_ai_alerts import AlertRule
from app.services.alert_service import AlertEvent, AlertService, AlertSignal, condition_matches


def _rule(
    *,
    condition_type: str = "PRICE_THRESHOLD",
    rule_id: str = "rule-1",
    is_active: bool = True,
    threshold_value: float = 100.0,
    comparison_operator: str = "GTE",
    cooldown_minutes: int = 60,
) -> AlertRule:
    return AlertRule(
        rule_id=rule_id,
        rule_name="Test alert",
        condition_type=condition_type,
        target_symbol_or_goal="AAPL",
        comparison_operator=comparison_operator,
        threshold_value=threshold_value,
        cooldown_minutes=cooldown_minutes,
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
    repository = AlertRepository(writer.settings.local_db_path)
    repository.settings = writer.settings
    repository.create_rule("user-a", _rule(rule_id="rule-1"))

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


def test_cooldown_enforced_and_resets_after_cooldown_period():
    from datetime import timedelta

    events: list[AlertEvent] = []
    last_event_by_rule: dict[tuple[str, str], datetime] = {}

    class TrackingWriter:
        def insert_once(self, event: AlertEvent) -> bool:
            events.append(event)
            last_event_by_rule[(event.user_id, event.rule_id)] = event.created_at
            return True

        def get_last_event_time(self, user_id: str, rule_id: str) -> datetime | None:
            return last_event_by_rule.get((user_id, rule_id))

    current_time = datetime(2026, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
    service = AlertService(
        sources={"price": lambda _u, _r: AlertSignal(150, {"symbol": "AAPL"})},
        event_writer=TrackingWriter(),
        clock=lambda: current_time,
    )
    rule = _rule(rule_id="rule-cd", threshold_value=100)

    # Initial trigger at 10:00:00 -> Event 1 created
    res1 = service.evaluate_rules("user-a", [rule])
    assert res1["events_created"] == 1
    assert len(events) == 1
    assert events[0].created_at == current_time

    # Run at 10:15:00 (15 min < 60 min cooldown) -> in cooldown, no event created
    current_time += timedelta(minutes=15)
    res2 = service.evaluate_rules("user-a", [rule])
    assert res2["signals_matched"] == 1
    assert res2["events_created"] == 0
    assert len(events) == 1

    # Run at 11:05:00 (65 min >= 60 min cooldown) -> cooldown expired, Event 2 created
    current_time = datetime(2026, 1, 1, 11, 5, 0, tzinfo=timezone.utc)
    res3 = service.evaluate_rules("user-a", [rule])
    assert res3["signals_matched"] == 1
    assert res3["events_created"] == 1
    assert len(events) == 2
    assert events[1].event_id != events[0].event_id
    assert events[1].dedupe_key != events[0].dedupe_key


def test_cooldown_suppresses_fluctuating_price_events():
    from datetime import timedelta

    events: list[AlertEvent] = []
    last_event_by_rule: dict[tuple[str, str], datetime] = {}

    class TrackingWriter:
        def insert_once(self, event: AlertEvent) -> bool:
            events.append(event)
            last_event_by_rule[(event.user_id, event.rule_id)] = event.created_at
            return True

        def get_last_event_time(self, user_id: str, rule_id: str) -> datetime | None:
            return last_event_by_rule.get((user_id, rule_id))

    current_price = 101.0
    current_time = datetime(2026, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
    service = AlertService(
        sources={"price": lambda _u, _r: AlertSignal(current_price, {"symbol": "AAPL"})},
        event_writer=TrackingWriter(),
        clock=lambda: current_time,
    )
    rule = _rule(rule_id="price-fluctuate", threshold_value=100)

    # 10:00 - Price is 101.0 -> fires
    assert service.evaluate_rules("user-a", [rule])["events_created"] == 1

    # 10:01 - Price fluctuates to 101.5 -> condition matches, but cooldown suppresses
    current_time += timedelta(minutes=1)
    current_price = 101.5
    res = service.evaluate_rules("user-a", [rule])
    assert res["signals_matched"] == 1
    assert res["events_created"] == 0

    # 10:02 - Price fluctuates to 102.0 -> condition matches, cooldown suppresses
    current_time += timedelta(minutes=1)
    current_price = 102.0
    assert service.evaluate_rules("user-a", [rule])["events_created"] == 0

    assert len(events) == 1


def test_binary_condition_re_alerts_after_cooldown():
    from datetime import timedelta

    events: list[AlertEvent] = []
    last_event_by_rule: dict[tuple[str, str], datetime] = {}

    class TrackingWriter:
        def insert_once(self, event: AlertEvent) -> bool:
            events.append(event)
            last_event_by_rule[(event.user_id, event.rule_id)] = event.created_at
            return True

        def get_last_event_time(self, user_id: str, rule_id: str) -> datetime | None:
            return last_event_by_rule.get((user_id, rule_id))

    current_time = datetime(2026, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
    service = AlertService(
        sources={
            "goal": lambda _u, _r: AlertSignal(
                value=40,
                triggered=True,
                payload={"goal_id": "goal-1", "is_on_track": False},
                condition_key="goal-1:off-track",
            )
        },
        event_writer=TrackingWriter(),
        clock=lambda: current_time,
    )
    rule = _rule(rule_id="goal-re-alert", condition_type="GOAL_OFF_TRACK")

    # Initial trigger
    assert service.evaluate_rules("user-a", [rule])["events_created"] == 1

    # In cooldown (30 min)
    current_time += timedelta(minutes=30)
    assert service.evaluate_rules("user-a", [rule])["events_created"] == 0

    # Past cooldown (70 min) -> stable/binary condition re-alerts!
    current_time += timedelta(minutes=40)
    assert service.evaluate_rules("user-a", [rule])["events_created"] == 1
    assert len(events) == 2


def test_pct_change_does_not_multiply_by_100_and_compares_percentage_points(monkeypatch):
    from types import SimpleNamespace

    from app.jobs.evaluate_alerts import _default_sources
    from app.services.market_service import market_service

    # quote.change_pct = 0.75 (meaning 0.75%).
    quote_mock = SimpleNamespace(
        price=220.0,
        change_pct=0.75,
        currency="USD",
        symbol="AAPL",
        freshness=SimpleNamespace(value="REAL_TIME"),
        is_stale=False,
        as_of="2026-01-01T00:00:00Z",
    )

    async def mock_get_quote(*args, **kwargs):
        return quote_mock

    monkeypatch.setattr(market_service, "get_quote_with_freshness", mock_get_quote)
    sources = _default_sources()

    # Rule with threshold_value=0.5 -> 0.75 > 0.5 -> triggers
    rule_05 = _rule(condition_type="PCT_CHANGE", threshold_value=0.5)
    signal = sources["price"]("user-a", rule_05)
    assert signal is not None
    assert signal.value == 0.75  # Verified: NOT 75.0
    assert (
        condition_matches(signal.value, rule_05.comparison_operator, rule_05.threshold_value)
        is True
    )

    # Rule with threshold_value=50.0 (if old bug existed, 75 > 50 would trigger)
    rule_50 = _rule(condition_type="PCT_CHANGE", threshold_value=50.0)
    assert (
        condition_matches(signal.value, rule_50.comparison_operator, rule_50.threshold_value)
        is False
    )


def test_sqlite_event_writer_get_last_event_time(tmp_path):
    writer = DatabaseAlertEventWriter.__new__(DatabaseAlertEventWriter)
    writer.settings = SimpleNamespace(
        app_persistence="sqlite", local_db_path=tmp_path / "alerts.sqlite3"
    )
    # When table does not exist
    assert writer.get_last_event_time("user-a", "rule-1") is None

    # Insert event at T1
    t1 = datetime(2026, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
    event1 = AlertEvent(
        user_id="user-a",
        event_id="event-1",
        rule_id="rule-1",
        dedupe_key="dedupe-1",
        event_type="price",
        payload={"symbol": "AAPL"},
        created_at=t1,
    )
    repository = AlertRepository(writer.settings.local_db_path)
    repository.settings = writer.settings
    repository.create_rule("user-a", _rule(rule_id="rule-1"))
    assert writer.insert_once(event1) is True

    last_time = writer.get_last_event_time("user-a", "rule-1")
    assert last_time == t1

    # Insert event at T2 for same rule
    t2 = datetime(2026, 1, 1, 11, 30, 0, tzinfo=timezone.utc)
    event2 = AlertEvent(
        user_id="user-a",
        event_id="event-2",
        rule_id="rule-1",
        dedupe_key="dedupe-2",
        event_type="price",
        payload={"symbol": "AAPL"},
        created_at=t2,
    )
    assert writer.insert_once(event2) is True
    assert writer.get_last_event_time("user-a", "rule-1") == t2

    # Different rule returns None
    assert writer.get_last_event_time("user-a", "rule-other") is None


@pytest.mark.asyncio
async def test_evaluator_raises_if_called_inside_asyncio_loop():
    from app.jobs.evaluate_alerts import _run_async

    async def noop():
        pass

    coro = noop()
    try:
        with pytest.raises(RuntimeError, match="outside an active asyncio loop"):
            _run_async(coro)
    finally:
        coro.close()
