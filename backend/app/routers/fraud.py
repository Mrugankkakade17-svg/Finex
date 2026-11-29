"""Authenticated fraud analysis and false-positive feedback API routes."""

from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from ai.fraud.redaction import redact_sensitive_data
from app.auth.principal import Principal, get_current_principal
from app.core.responses import APIResponse
from app.repositories.fraud_repository import FraudRepositoryError, fraud_repository
from app.schemas.scam import (
    FalsePositiveFeedbackRequest,
    FalsePositiveFeedbackResponse,
    ScamAnalysisRequest,
    ScamAnalysisResponse,
)
from app.services.scam_service import scam_service

router = APIRouter(
    prefix="/api/v1/fraud",
    tags=["Sprint 6 - Fraud Analysis"],
    dependencies=[Depends(get_current_principal)],
)


def _correlation_id(request: Request) -> str:
    return getattr(request.state, "correlation_id", str(uuid4()))


def _persistence_unavailable(error: FraudRepositoryError) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Fraud persistence is unavailable.",
    )


@router.post("/analyze", status_code=status.HTTP_201_CREATED)
def analyze_message(
    payload: ScamAnalysisRequest,
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    """Analyze a message and persist only its redacted form for the authenticated owner."""
    result = scam_service.analyze_message(payload, user_id=principal.user_id)
    try:
        fraud_repository.save_check(principal.user_id, result)
    except FraudRepositoryError as exc:
        raise _persistence_unavailable(exc) from exc

    return APIResponse.success(
        message="Fraud analysis completed",
        data=result.model_dump(),
        status_code=status.HTTP_201_CREATED,
        correlation_id=_correlation_id(request),
    )


@router.post("/feedback", status_code=status.HTTP_201_CREATED)
def submit_false_positive(
    payload: FalsePositiveFeedbackRequest,
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    """Record false-positive feedback only against the caller's own persisted check."""
    if len(payload.feedback_category) > 40:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="feedback_category must be at most 40 characters.",
        )
    feedback_id = f"fb_{uuid4().hex}"
    notes = (
        redact_sensitive_data(payload.user_comments).redacted_text
        if payload.user_comments
        else None
    )
    try:
        row = fraud_repository.submit_feedback(
            user_id=principal.user_id,
            check_id=payload.analysis_id,
            feedback_id=feedback_id,
            feedback_label=payload.feedback_category,
            notes=notes,
        )
    except FraudRepositoryError as exc:
        raise _persistence_unavailable(exc) from exc
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fraud check not found.")

    return APIResponse.success(
        message="False-positive feedback recorded",
        data=FalsePositiveFeedbackResponse(**row).model_dump(),
        status_code=status.HTTP_201_CREATED,
        correlation_id=_correlation_id(request),
    )


@router.get("/feedback")
def list_feedback(
    request: Request,
    principal: Principal = Depends(get_current_principal),
    limit: int = Query(default=50, ge=1, le=100),
):
    """List only the authenticated user's feedback records."""
    try:
        rows = fraud_repository.list_feedback(user_id=principal.user_id, limit=limit)
    except FraudRepositoryError as exc:
        raise _persistence_unavailable(exc) from exc
    return APIResponse.success(
        message="Fraud feedback retrieved",
        data=[FalsePositiveFeedbackResponse(**row).model_dump() for row in rows],
        correlation_id=_correlation_id(request),
    )


@router.get("/feedback/{feedback_id}")
def get_feedback(
    feedback_id: str,
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    """Get a feedback record only when it belongs to the authenticated user."""
    try:
        row = fraud_repository.get_feedback(user_id=principal.user_id, feedback_id=feedback_id)
    except FraudRepositoryError as exc:
        raise _persistence_unavailable(exc) from exc
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feedback not found.")
    return APIResponse.success(
        message="Fraud feedback retrieved",
        data=FalsePositiveFeedbackResponse(**row).model_dump(),
        correlation_id=_correlation_id(request),
    )
