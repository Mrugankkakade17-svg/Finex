"""
Router for Sprint 6: Smart Alert Rules, Evaluation, and In-App Notifications.
In-app notification center is the authoritative record; FCM delivery is best-effort.
"""

from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.auth.principal import Principal, get_current_principal
from app.core.responses import APIResponse
from app.repositories.alert_repository import alert_repository
from app.schemas.sprint6_ai_alerts import (
    AlertRule,
    AlertRuleCreate,
    AlertRulePatch,
    NotificationPreferencesPatch,
)

router = APIRouter(
    prefix="/api/v1/alerts",
    tags=["Sprint 6 - Alerts & Notifications"],
    dependencies=[Depends(get_current_principal)],
)


@router.get("/rules", summary="List configured smart alert rules")
def list_rules(
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    correlation_id = getattr(request.state, "correlation_id", str(uuid4()))
    rules = alert_repository.list_rules(principal.user_id)
    return APIResponse.success(
        message="Alert rules retrieved",
        data=[r.model_dump() for r in rules],
        correlation_id=correlation_id,
    )


@router.post("/rules", summary="Create a new alert rule")
def create_rule(
    rule_in: AlertRuleCreate,
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    correlation_id = getattr(request.state, "correlation_id", str(uuid4()))
    rule_id = f"rule-{uuid4().hex[:8]}"

    rule = AlertRule(
        rule_id=rule_id,
        rule_name=rule_in.rule_name,
        condition_type=rule_in.condition_type,
        target_symbol_or_goal=rule_in.target_symbol_or_goal,
        comparison_operator=rule_in.comparison_operator,
        threshold_value=rule_in.threshold_value,
        cooldown_minutes=rule_in.cooldown_minutes,
        is_active=True,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    alert_repository.create_rule(principal.user_id, rule)

    return APIResponse.success(
        message="Alert rule created",
        data=rule.model_dump(),
        correlation_id=correlation_id,
    )


@router.patch("/rules/{rule_id}", summary="Update an alert rule")
def update_rule(
    rule_id: str,
    rule_patch: AlertRulePatch,
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    correlation_id = getattr(request.state, "correlation_id", str(uuid4()))
    rule = alert_repository.update_rule(
        principal.user_id,
        rule_id,
        rule_patch.model_dump(exclude_unset=True),
    )
    if rule is None:
        raise HTTPException(status_code=404, detail="Alert rule not found.")
    return APIResponse.success(
        message="Alert rule updated",
        data=rule.model_dump(),
        correlation_id=correlation_id,
    )


@router.delete("/rules/{rule_id}", summary="Delete or deactivate an alert rule")
def delete_rule(
    rule_id: str,
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    correlation_id = getattr(request.state, "correlation_id", str(uuid4()))
    if not alert_repository.delete_rule(principal.user_id, rule_id):
        raise HTTPException(status_code=404, detail="Alert rule not found.")
    return APIResponse.success(
        message="Alert rule deleted",
        data={"rule_id": rule_id, "deleted": True},
        correlation_id=correlation_id,
    )


@router.get("/notifications", summary="List in-app notifications with unread counts")
def list_notifications(
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    correlation_id = getattr(request.state, "correlation_id", str(uuid4()))
    notifications = alert_repository.list_notifications(principal.user_id)
    unread = sum(1 for n in notifications if not n.is_read)
    return APIResponse.success(
        message="Notifications retrieved",
        data={
            "unread_count": unread,
            "notifications": [n.model_dump() for n in notifications],
        },
        correlation_id=correlation_id,
    )


@router.get("/preferences", summary="Get notification delivery preferences")
def get_preferences(
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    correlation_id = getattr(request.state, "correlation_id", str(uuid4()))
    preferences = alert_repository.get_preferences(principal.user_id)
    return APIResponse.success(
        message="Notification preferences retrieved",
        data=preferences.model_dump(),
        correlation_id=correlation_id,
    )


@router.patch("/preferences", summary="Update notification delivery preferences")
def update_preferences(
    preferences_patch: NotificationPreferencesPatch,
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    correlation_id = getattr(request.state, "correlation_id", str(uuid4()))
    preferences = alert_repository.update_preferences(
        principal.user_id,
        preferences_patch.model_dump(exclude_unset=True),
    )
    return APIResponse.success(
        message="Notification preferences updated",
        data=preferences.model_dump(),
        correlation_id=correlation_id,
    )


@router.get("/events", summary="List the authenticated user's alert events")
def list_events(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    rule_id: str | None = None,
    principal: Principal = Depends(get_current_principal),
):
    correlation_id = getattr(request.state, "correlation_id", str(uuid4()))
    events = alert_repository.list_events(principal.user_id, limit=limit, rule_id=rule_id)
    return APIResponse.success(
        message="Alert events retrieved",
        data=[event.model_dump() for event in events],
        correlation_id=correlation_id,
    )


@router.post("/notifications/{notif_id}/read", summary="Mark an in-app notification as read")
def mark_read(
    notif_id: str,
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    correlation_id = getattr(request.state, "correlation_id", str(uuid4()))
    notification = alert_repository.mark_read(principal.user_id, notif_id)
    if notification is not None:
        return APIResponse.success(
            message="Notification marked as read",
            data=notification.model_dump(),
            correlation_id=correlation_id,
        )
    raise HTTPException(status_code=404, detail="Notification not found.")
