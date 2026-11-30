"""Rule evaluation and idempotent alert-event creation.

Feature data is supplied by service-call adapters. This service deliberately
does not query portfolio, market, goal, or learning tables itself.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Mapping, Protocol
from uuid import NAMESPACE_URL, uuid5

from app.schemas.sprint6_ai_alerts import AlertRule


@dataclass(frozen=True, slots=True)
class AlertSignal:
    """A source-service observation normalized for rule comparison."""

    value: float
    payload: Mapping[str, Any]
    triggered: bool | None = None
    condition_key: str | None = None


@dataclass(frozen=True, slots=True)
class AlertEvent:
    user_id: str
    event_id: str
    rule_id: str
    dedupe_key: str
    event_type: str
    payload: Mapping[str, Any]
    created_at: datetime


class AlertEventWriter(Protocol):
    def insert_once(self, event: AlertEvent) -> bool: ...


def _as_utc(dt: datetime | str | None) -> datetime | None:
    if dt is None:
        return None
    if isinstance(dt, str):
        parsed = datetime.fromisoformat(dt)
    else:
        parsed = dt
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


SourceCall = Callable[[str, AlertRule], AlertSignal | None]

_SOURCE_BY_CONDITION = {
    "PRICE_THRESHOLD": "price",
    "PCT_CHANGE": "price",
    "CONCENTRATION_LIMIT": "drift",
    "DRIFT": "drift",
    "GOAL_OFF_TRACK": "goal",
    "STREAK": "streak",
}
logger = logging.getLogger(__name__)


def condition_matches(value: float, operator: str, threshold: float) -> bool:
    """Apply a finite numeric comparator with the alert-rule contract operators."""
    if not math.isfinite(value) or not math.isfinite(threshold):
        return False
    normalized = operator.strip().upper()
    if normalized == "GT":
        return value > threshold
    if normalized == "GTE":
        return value >= threshold
    if normalized == "LT":
        return value < threshold
    if normalized == "LTE":
        return value <= threshold
    if normalized == "EQ":
        return value == threshold
    return False


def _dedupe_key(
    rule: AlertRule,
    source: str,
    signal: AlertSignal,
    last_event_time: datetime | None = None,
) -> str:
    condition = signal.condition_key
    if condition is None:
        condition = json.dumps(
            {
                "operator": rule.comparison_operator,
                "threshold": rule.threshold_value,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
    last_marker = (
        last_event_time.astimezone(timezone.utc).isoformat()
        if last_event_time is not None
        else "initial"
    )
    identity = (
        f"{rule.rule_id}\n{rule.condition_type}\n{rule.target_symbol_or_goal}"
        f"\n{source}\n{condition}\n{last_marker}"
    )
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


class AlertService:
    """Evaluate user-owned rules using injected feature services and event storage."""

    def __init__(
        self,
        *,
        sources: Mapping[str, SourceCall],
        event_writer: AlertEventWriter,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self.sources = {key.strip().lower(): value for key, value in sources.items()}
        self.event_writer = event_writer
        self.clock = clock

    def _get_last_event_time(self, user_id: str, rule_id: str) -> datetime | None:
        getter = getattr(self.event_writer, "get_last_event_time", None)
        if callable(getter):
            val = getter(user_id, rule_id)
            return _as_utc(val)
        return None

    def evaluate_rules(self, user_id: str, rules: list[AlertRule]) -> dict[str, int]:
        """Evaluate active rules and insert each matching condition once."""
        if not user_id.strip():
            raise ValueError("user_id is required")
        result = {
            "rules_seen": len(rules),
            "signals_matched": 0,
            "events_created": 0,
            "rules_failed": 0,
        }
        now = _as_utc(self.clock())
        assert now is not None
        for rule in rules:
            if not rule.is_active:
                continue
            source = _SOURCE_BY_CONDITION.get(rule.condition_type.strip().upper())
            if source is None:
                continue
            try:
                source_call = self.sources.get(source)
                if source_call is None:
                    raise RuntimeError(f"No {source!r} alert source service is configured")
                signal = source_call(user_id, rule)
                if signal is None:
                    continue
                matched = (
                    signal.triggered
                    if signal.triggered is not None
                    else condition_matches(
                        signal.value, rule.comparison_operator, rule.threshold_value
                    )
                )
                if not matched:
                    continue
                result["signals_matched"] += 1

                # Cooldown check: enforce configured cooldown based on prior event time.
                last_event_time = self._get_last_event_time(user_id, rule.rule_id)
                if last_event_time is not None:
                    cooldown_delta = timedelta(minutes=max(0, rule.cooldown_minutes))
                    if now < last_event_time or (now - last_event_time) < cooldown_delta:
                        continue

                dedupe_key = _dedupe_key(rule, source, signal, last_event_time)
                event = AlertEvent(
                    user_id=user_id,
                    event_id=str(uuid5(NAMESPACE_URL, f"finex-alert:{user_id}:{dedupe_key}")),
                    rule_id=rule.rule_id,
                    dedupe_key=dedupe_key,
                    event_type=source,
                    payload={
                        "rule_name": rule.rule_name,
                        "condition_type": rule.condition_type,
                        "target": rule.target_symbol_or_goal,
                        "operator": rule.comparison_operator,
                        "threshold": rule.threshold_value,
                        "observed_value": signal.value,
                        **dict(signal.payload),
                    },
                    created_at=now,
                )
                result["events_created"] += int(self.event_writer.insert_once(event))
            except Exception:
                result["rules_failed"] += 1
                logger.exception("Alert rule evaluation failed for user-scoped rule")
        return result
