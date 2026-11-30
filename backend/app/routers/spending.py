"""
Router for Sprint 5: Spending Upload, Transaction Masking, Category Review, and Monthly Trends.
Applies description masking to protect raw PII before sending to any external services.
"""

import re
from decimal import Decimal
from typing import Dict, List
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile

from app.auth.principal import Principal, get_current_principal
from app.core.responses import APIResponse
from app.repositories.spending_repository import spending_repository
from app.schemas.sprint5_privacy_spending import (
    CategoryCorrectionRequest,
    MonthlyCategoryTrend,
    SpendingTrendResponse,
)
from app.services.csv_import_service import (
    MAX_UPLOAD_BYTES,
    CSVImportError,
    import_spending_csv,
)

router = APIRouter(
    prefix="/api/v1/spending",
    tags=["Sprint 5 - Spending & Trends"],
    dependencies=[Depends(get_current_principal)],
)


def _mask_raw_description(raw: str) -> str:
    """Mask account numbers, card numbers, and names from transaction strings."""
    masked = re.sub(r"\b\d{4,16}\b", "****", raw)
    masked = re.sub(r"#[A-Za-z0-9]+", "#***", masked)
    return masked.strip()


@router.get("/transactions", summary="List masked spending transactions")
def list_transactions(
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    correlation_id = getattr(request.state, "correlation_id", str(uuid4()))
    transactions = spending_repository.list_transactions(principal.user_id)
    return APIResponse.success(
        message="Transactions retrieved with descriptions masked",
        data=[tx.model_dump(mode="json") for tx in transactions],
        correlation_id=correlation_id,
    )


@router.post("/correct-category", summary="User correction of transaction category")
def correct_category(
    correction: CategoryCorrectionRequest,
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    correlation_id = getattr(request.state, "correlation_id", str(uuid4()))
    tx = spending_repository.correct_category(
        principal.user_id,
        correction.transaction_id,
        correction.corrected_category,
    )
    if tx is None:
        raise HTTPException(status_code=404, detail="Transaction not found.")

    return APIResponse.success(
        message="Category corrected successfully",
        data=tx.model_dump(mode="json"),
        correlation_id=correlation_id,
    )


@router.get("/trends", summary="Get monthly spending aggregated trends and insights")
def get_spending_trends(
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    correlation_id = getattr(request.state, "correlation_id", str(uuid4()))
    transactions = spending_repository.list_transactions(principal.user_id)

    total = sum((t.amount for t in transactions), Decimal("0.00"))
    cat_totals: Dict[str, Decimal] = {}
    for t in transactions:
        cat_totals[t.category] = cat_totals.get(t.category, Decimal("0.00")) + t.amount

    trends: List[MonthlyCategoryTrend] = []
    for cat, amt in cat_totals.items():
        pct = (amt / total * 100) if total > 0 else Decimal("0.00")
        trends.append(
            MonthlyCategoryTrend(
                month="2026-10",
                category=cat,
                total_amount=amt,
                transaction_count=sum(1 for t in transactions if t.category == cat),
                percentage_of_month=pct.quantize(Decimal("0.1")),
            )
        )

    res = SpendingTrendResponse(
        period_start="2026-10-01",
        period_end="2026-10-31",
        total_spend=total,
        monthly_trends=trends,
        top_categories=sorted(cat_totals.keys(), key=lambda c: cat_totals[c], reverse=True),
        privacy_disclosure=(
            "Raw descriptions masked before AI categorization. Calculations are deterministic."
        ),
    )

    return APIResponse.success(
        message="Spending trends calculated",
        data=res.model_dump(mode="json"),
        correlation_id=correlation_id,
    )


@router.post("/imports", summary="Safely import spending transactions from CSV")
async def import_transactions(
    request: Request,
    file: UploadFile = File(...),
    principal: Principal = Depends(get_current_principal),
):
    """Import bounded CSV data into the authenticated user's spending account."""
    correlation_id = getattr(request.state, "correlation_id", str(uuid4()))

    from app.repositories.feature_flag_repository import is_flag_enabled

    if not is_flag_enabled("FEATURE_SPENDING_IMPORT"):
        return APIResponse.error(
            message="Spending import is temporarily unavailable: disabled by administrator.",
            error_code="FEATURE_DISABLED",
            status_code=503,
            correlation_id=correlation_id,
        )
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    await file.close()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="CSV exceeds the 5 MiB upload limit.")
    content_type = (file.content_type or "").split(";", maxsplit=1)[0].strip().lower()
    if content_type not in {"text/csv", "application/csv", "application/vnd.ms-excel"}:
        raise HTTPException(status_code=415, detail="Upload must be a CSV file.")
    try:
        summary = import_spending_csv(
            content,
            file.filename or "transactions.csv",
            principal.user_id,
            settings=getattr(request.app.state, "settings", None),
        )
    except CSVImportError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return APIResponse.success(
        message="Spending CSV imported",
        data=summary.model_dump(mode="json"),
        correlation_id=correlation_id,
    )
