"""
Router for Sprint 5: Privacy Controls, Consent Review, Data Export & Deletion Requests.
Enforces non-destructive audit history and explicit confirmation.

Learning data (lesson progress and quiz attempts) is included in EXPORT and
erased on DELETE via LearningRepository, satisfying the GDPR coverage
requirement introduced by S5-MR02.
"""

from datetime import datetime, timezone
from typing import Dict, List
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from app.auth.principal import Principal, get_current_principal
from app.core.responses import APIResponse
from app.repositories.learning_repository import learning_repository
from app.schemas.sprint5_privacy_spending import (
    ConsentAuditRecord,
    PrivacyActionRequest,
    PrivacyActionResponse,
)
from app.services.privacy_registry import privacy_registry

router = APIRouter(
    prefix="/api/v1/privacy",
    tags=["Sprint 5 - Privacy Controls"],
    dependencies=[Depends(get_current_principal)],
)

# Consent history and privacy requests are isolated by authenticated principal.
_audit_history: Dict[str, List[ConsentAuditRecord]] = {}
_privacy_requests: Dict[tuple[str, str], PrivacyActionResponse] = {}
_privacy_export_bundles: Dict[tuple[str, str], dict] = {}


def _history_for_user(user_id: str) -> List[ConsentAuditRecord]:
    """Return the consent history belonging only to this user."""
    if user_id not in _audit_history:
        _audit_history[user_id] = [
            ConsentAuditRecord(
                consent_version="v1.0",
                granted_at="2026-09-01T10:00:00Z",
                is_active=True,
            )
        ]
    return _audit_history[user_id]


@router.get("/consent", summary="Review current consent status and audit history")
def get_consent_status(
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    correlation_id = getattr(request.state, "correlation_id", str(uuid4()))
    audit_history = _history_for_user(principal.user_id)
    return APIResponse.success(
        message="Consent status retrieved",
        data={
            "current_consent_version": "v1.0",
            "is_consent_active": any(c.is_active for c in audit_history),
            "audit_history": [c.model_dump() for c in audit_history],
        },
        correlation_id=correlation_id,
    )


@router.post("/action", summary="Submit privacy action: EXPORT, DELETE, or REVOKE_CONSENT")
def handle_privacy_action(
    action_req: PrivacyActionRequest,
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    correlation_id = getattr(request.state, "correlation_id", str(uuid4()))

    if not action_req.confirm_explicit:
        raise HTTPException(
            status_code=400,
            detail="Explicit user confirmation is mandatory for privacy lifecycle actions.",
        )

    req_id = f"priv-{uuid4().hex[:8]}"
    now_iso = datetime.now(timezone.utc).isoformat()

    if action_req.action == "REVOKE_CONSENT":
        for rec in _history_for_user(principal.user_id):
            if rec.is_active:
                rec.is_active = False
                rec.revoked_at = now_iso
        msg = "Consent successfully revoked. Data collection paused."
        url = None
    elif action_req.action == "EXPORT":
        # Keep the snapshot tied to the authenticated user and request ID so the
        # returned download URL serves the data captured for this export request.
        _privacy_export_bundles[(principal.user_id, req_id)] = {
            "request_id": req_id,
            "exported_at": now_iso,
            "learning": learning_repository.export_user_data(principal.user_id),
            "data": privacy_registry.export_user_data(principal.user_id),
        }
        msg = "Data export bundle queued. Ready for secure download."
        url = f"/api/v1/privacy/export-bundle/{req_id}.json"
    else:  # DELETE
        privacy_registry.delete_user_data(principal.user_id)
        learning_repository.delete_user_data(principal.user_id)
        _audit_history.pop(principal.user_id, None)
        for key in [
            key
            for key in _privacy_requests
            if key[0] == principal.user_id
        ]:
            _privacy_requests.pop(key, None)
        for key in [
            key
            for key in _privacy_export_bundles
            if key[0] == principal.user_id
        ]:
            _privacy_export_bundles.pop(key, None)
        msg = (
            "Controlled account erasure completed. "
            "Registered principal-owned data has been deleted."
        )
        url = None

    response_data = PrivacyActionResponse(
        request_id=req_id,
        action=action_req.action,
        status="COMPLETED",
        requested_at=now_iso,
        message=msg,
        download_url=url,
    )
    _privacy_requests[(principal.user_id, req_id)] = response_data

    return APIResponse.success(
        message="Privacy action recorded",
        data=response_data.model_dump(),
        correlation_id=correlation_id,
    )


@router.get("/export-bundle/{request_id}.json", summary="Download a privacy export bundle")
def download_privacy_export_bundle(
    request_id: str,
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    """Return the export snapshot only to the user who requested it."""
    bundle = _privacy_export_bundles.get((principal.user_id, request_id))
    if bundle is None:
        raise HTTPException(status_code=404, detail="Export bundle not found")
    return JSONResponse(
        content=bundle,
        headers={"Content-Disposition": f'attachment; filename="{request_id}.json"'},
    )
