"""
Read-Only User-Scoped AI Context Service (S5-LI01).

Assembles authoritative, deterministic financial context across:
  A. Portfolio Summary & Analytics (S3-PA01)
  B. Goal Progress & Documented Contribution Math (S3-LI02)
  C. Risk Profile & Scored Dimensions

STRICT CONSTRAINTS & NON-NEGOTIABLES:
- READ-ONLY GUARANTEE: Zero mutation paths. Never inserts, updates, deletes,
  or modifies financial records, accounts, goals, holdings, or risk profiles.
- MULTI-TENANT ISOLATION: Scoped strictly to authenticated principal/user_id.
  Never cross-reads or leaks data between distinct user tenants.
- DETERMINISTIC OUTPUT: Formats metrics directly from authoritative services;
  never invents, fabricates, or estimates missing figures.
- EDUCATIONAL BOUNDARIES: Flags incomplete/unavailable data transparently;
  preserves disclaimer stating calculations are analytical and not licensed advice.
"""

from __future__ import annotations

import asyncio
import logging
import math
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Callable, Dict, List, Mapping, Optional, Union

from pydantic import BaseModel, ConfigDict, Field

from app.auth.principal import Principal
from app.repositories.risk_repository import (
    RiskRepository,
)
from app.repositories.risk_repository import (
    risk_repository as default_risk_repo,
)
from app.repositories.user_repository import (
    UserRepository,
)
from app.repositories.user_repository import (
    user_repository as default_user_repo,
)
from app.services.goal_service import (
    ASSUMPTIONS_STATEMENT as GOAL_ASSUMPTIONS_STATEMENT,
)
from app.services.goal_service import (
    MONTHLY_CONTRIBUTION_FORMULA_SUMMARY as GOAL_FORMULA_SUMMARY,
)
from app.services.goal_service import (
    GoalService,
    parse_iso_date,
)
from app.services.goal_service import (
    goal_service as default_goal_service,
)
from app.services.portfolio_analytics_service import (
    calculate_portfolio_analytics,
)
from app.services.portfolio_service import (
    PortfolioService,
)
from app.services.portfolio_service import (
    portfolio_service as default_portfolio_service,
)

CENT = Decimal("0.01")
FOUR_PLACES = Decimal("0.0001")
ZERO_DECIMAL = Decimal("0.00")
HUNDRED_DECIMAL = Decimal("100.00")
logger = logging.getLogger(__name__)


def _to_decimal(val: Any) -> Decimal:
    """Safely convert a monetary value to a 2-decimal quantized Decimal."""
    if val is None:
        return ZERO_DECIMAL
    if isinstance(val, Decimal):
        return val.quantize(CENT, rounding=ROUND_HALF_UP)
    if isinstance(val, (int, str)):
        return Decimal(str(val)).quantize(CENT, rounding=ROUND_HALF_UP)
    if isinstance(val, float):
        return Decimal(f"{val:.4f}").quantize(CENT, rounding=ROUND_HALF_UP)
    return Decimal(str(val)).quantize(CENT, rounding=ROUND_HALF_UP)


def _to_quantity_decimal(val: Any) -> Decimal:
    """Safely convert a share quantity to a 4-decimal quantized Decimal."""
    if val is None:
        return Decimal("0.0000")
    if isinstance(val, Decimal):
        return val.quantize(FOUR_PLACES, rounding=ROUND_HALF_UP)
    if isinstance(val, (int, str)):
        return Decimal(str(val)).quantize(FOUR_PLACES, rounding=ROUND_HALF_UP)
    if isinstance(val, float):
        return Decimal(f"{val:.4f}").quantize(FOUR_PLACES, rounding=ROUND_HALF_UP)
    return Decimal(str(val)).quantize(FOUR_PLACES, rounding=ROUND_HALF_UP)


EDUCATIONAL_BOUNDARY_DISCLAIMER = (
    "Educational and analytical context only. Not licensed personal financial advice. "
    "AI models cannot execute financial transactions, modify user records, or guarantee returns."
)

RISK_EDUCATIONAL_DISCLAIMER = (
    "Educational risk categorization only based on deterministic assessment rules. "
    "AI models cannot modify, calculate, or infer risk scores or categories."
)


# ---------------------------------------------------------------------------
# Typed Output Contracts for AI Context
# ---------------------------------------------------------------------------


class PortfolioHoldingContext(BaseModel):
    """Holding context for AI explanation."""

    model_config = ConfigDict(extra="forbid")

    symbol: str
    name: Optional[str] = None
    quantity: Decimal
    current_value: Decimal
    weight_pct: Optional[float] = None
    asset_class: Optional[str] = None
    sector: Optional[str] = None
    quote_source: Optional[str] = None
    quote_timestamp: Optional[datetime] = None
    data_status: Optional[str] = None


def _default_returns() -> Dict[str, Optional[float]]:
    return {
        "cumulative": None,
        "annualized": None,
        "daily_mean": None,
    }


def _default_var() -> Dict[str, Any]:
    return {
        "historical": None,
        "parametric": None,
        "confidence_level": 0.95,
        "horizon_days": 1,
    }


class AllocationBreakdown(BaseModel):
    """Asset or sector allocation breakdown item."""

    model_config = ConfigDict(extra="forbid")

    category: str
    value: Decimal
    percentage: float


class PortfolioAnalyticsContext(BaseModel):
    """Deterministic analytics from S3-PA01."""

    model_config = ConfigDict(extra="forbid")

    status: str = Field(..., description="COMPLETE, INSUFFICIENT_DATA, or NOT_CALCULATED")
    observation_count: int = 0
    returns: Dict[str, Optional[float]] = Field(default_factory=_default_returns)
    annualized_volatility: Optional[float] = None
    sharpe_ratio: Optional[float] = None
    beta: Optional[float] = None
    value_at_risk: Dict[str, Any] = Field(default_factory=_default_var)
    hhi: Optional[float] = None
    top_holdings: List[Dict[str, Any]] = Field(default_factory=list)
    limitations: List[str] = Field(default_factory=list)


class PortfolioContextItem(BaseModel):
    """Scoped summary of a single portfolio."""

    model_config = ConfigDict(extra="forbid")

    portfolio_id: str
    name: str
    portfolio_type: str
    currency: str
    total_value: Decimal
    total_cost: Decimal
    total_gain_loss: Decimal
    total_gain_loss_pct: float
    holdings_count: int
    top_holdings: List[PortfolioHoldingContext] = Field(default_factory=list)
    asset_allocation: List[AllocationBreakdown] = Field(default_factory=list)
    sector_allocation: List[AllocationBreakdown] = Field(default_factory=list)
    analytics: PortfolioAnalyticsContext
    data_status: Optional[str] = None
    quote_source: Optional[str] = None
    quote_timestamp: Optional[datetime] = None


class PortfolioSummaryContext(BaseModel):
    """Aggregated portfolio summary context for the authenticated user."""

    model_config = ConfigDict(extra="forbid")

    has_portfolio: bool
    portfolios_count: int
    total_portfolio_value: Decimal
    total_cost: Decimal
    total_gain_loss: Decimal
    total_gain_loss_pct: float
    portfolios: List[PortfolioContextItem] = Field(default_factory=list)
    status: str = Field(..., description="AVAILABLE, PARTIAL, EMPTY, or UNAVAILABLE")
    data_status: Optional[str] = None
    quote_source: Optional[str] = None
    quote_timestamp: Optional[datetime] = None
    notes: List[str] = Field(default_factory=list)


class GoalContextItem(BaseModel):
    """Detailed goal status matching S3-LI02 formula contracts."""

    model_config = ConfigDict(extra="forbid")

    goal_id: str
    title: str
    target_amount: Decimal
    current_amount: Decimal
    progress_pct: Decimal
    remaining_amount: Decimal
    surplus_amount: Decimal
    target_date: Optional[date] = None
    horizon_years: int
    months_remaining: int
    is_completed: bool
    is_overdue: bool
    is_on_track: bool
    configured_monthly_contribution: Decimal
    expected_annual_return_pct: Decimal
    required_monthly_contribution: Optional[Decimal] = None
    monthly_contribution_gap: Optional[Decimal] = None
    total_contributed: Decimal
    contributions_count: int
    last_contribution_date: Optional[date] = None


class GoalSummaryContext(BaseModel):
    """Aggregated goal progress context for the authenticated user."""

    model_config = ConfigDict(extra="forbid")

    has_goals: bool
    goals_count: int
    completed_goals_count: int
    on_track_goals_count: int
    total_target_amount: Decimal
    total_current_amount: Decimal
    overall_progress_pct: Decimal
    goals: List[GoalContextItem] = Field(default_factory=list)
    assumptions_statement: str = GOAL_ASSUMPTIONS_STATEMENT
    formula_summary: str = GOAL_FORMULA_SUMMARY
    status: str = Field(..., description="AVAILABLE, EMPTY, or UNAVAILABLE")
    notes: List[str] = Field(default_factory=list)


class RiskSummaryContext(BaseModel):
    """Risk scoring and categorization context for the authenticated user."""

    model_config = ConfigDict(extra="forbid")

    has_assessment: bool
    risk_score: Optional[float] = None
    risk_category: Optional[str] = None
    dimension_scores: Optional[Dict[str, Any]] = None
    questionnaire_version: Optional[str] = None
    status: str = Field(..., description="ASSESSED, NOT_ASSESSED, or UNAVAILABLE")
    assumptions_and_limitations: List[str] = Field(default_factory=list)
    educational_disclaimer: str = RISK_EDUCATIONAL_DISCLAIMER


def _risk_context_from_assessment(
    assessment: Mapping[str, Any],
    assumptions_and_limitations: List[str],
) -> RiskSummaryContext:
    score_value = assessment.get("score")
    score: Optional[float] = None
    if score_value is not None:
        if isinstance(score_value, bool):
            raise ValueError("Risk score must be a finite number from 0 to 100.")
        try:
            score = float(score_value)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("Risk score must be a finite number from 0 to 100.") from exc
        if not math.isfinite(score) or not 0 <= score <= 100:
            raise ValueError("Risk score must be a finite number from 0 to 100.")

    category = assessment.get("risk_profile") or assessment.get("risk_category")
    if category is not None:
        if not isinstance(category, str) or not category.strip():
            raise ValueError("Risk category must be a non-empty string.")
        category = category.strip()
    if score is None and category is None:
        raise ValueError("Assessment must contain a risk score or category.")

    questionnaire_version = assessment.get("questionnaire_version")
    if questionnaire_version is not None and (
        not isinstance(questionnaire_version, str) or not questionnaire_version.strip()
    ):
        raise ValueError("Questionnaire version must be a non-empty string.")

    dimensions = assessment.get("dimension_scores")
    if dimensions is not None:
        if not isinstance(dimensions, dict) or not all(isinstance(key, str) for key in dimensions):
            raise ValueError("Dimension scores must be a string-keyed object.")
        if not _is_json_compatible(dimensions):
            raise ValueError("Dimension scores contain unsupported or non-finite values.")

    return RiskSummaryContext(
        has_assessment=True,
        risk_score=score,
        risk_category=category,
        dimension_scores=dimensions,
        questionnaire_version=questionnaire_version,
        status="ASSESSED",
        assumptions_and_limitations=assumptions_and_limitations,
    )


def _is_json_compatible(value: Any) -> bool:
    if value is None or isinstance(value, (str, bool, int)):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, dict):
        return all(
            isinstance(key, str) and _is_json_compatible(item) for key, item in value.items()
        )
    if isinstance(value, (list, tuple)):
        return all(_is_json_compatible(item) for item in value)
    return False


class UserAIContext(BaseModel):
    """Root user-scoped AI context assembled across domain services."""

    model_config = ConfigDict(extra="forbid")

    user_id: str
    as_of: datetime
    portfolio: PortfolioSummaryContext
    goals: GoalSummaryContext
    risk: RiskSummaryContext
    overall_status: str = Field(..., description="COMPLETE, PARTIAL, or EMPTY")
    educational_boundary: str = EDUCATIONAL_BOUNDARY_DISCLAIMER
    data_status: Optional[str] = None
    quote_source: Optional[str] = None
    quote_timestamp: Optional[datetime] = None


# ---------------------------------------------------------------------------
# Read-Only Service Implementation
# ---------------------------------------------------------------------------


class AIContextService:
    """
    Read-only service that gathers authoritative user context across
    portfolio analytics, goals, and risk profiles for the AI reasoning pipeline.

    Strict Architectural Boundaries:
    1. Zero write methods: Exposes NO insert, update, delete, or save operations.
    2. Strict multi-tenant isolation: Scoped exclusively to the authenticated user.
    3. Reuses authoritative feature services (S3-PA01, S3-LI02, Risk).
    4. Deterministic fallbacks for empty or uncalculated metrics.
    """

    def __init__(
        self,
        portfolio_service: Optional[PortfolioService] = None,
        goal_service: Optional[GoalService] = None,
        risk_repository: Optional[RiskRepository] = None,
        user_repository: Optional[UserRepository] = None,
        risk_provider: Optional[Callable[[str], Optional[Dict[str, Any]]]] = None,
    ) -> None:
        self.portfolio_service = portfolio_service or default_portfolio_service
        self.goal_service = goal_service or default_goal_service
        self.risk_repository = risk_repository or default_risk_repo
        self.user_repository = user_repository or default_user_repo
        self._custom_risk_provider = risk_provider

    @staticmethod
    def normalize_user_id(principal_or_id: Union[str, Principal]) -> str:
        """Validate and return canonical user_id from Principal or string."""
        if isinstance(principal_or_id, Principal):
            user_id = principal_or_id.user_id
        elif isinstance(principal_or_id, str):
            user_id = principal_or_id
        else:
            raise ValueError("user_id must be a Principal instance or non-empty string.")

        normalized = str(user_id).strip()
        if not normalized:
            raise ValueError("user_id cannot be blank or empty.")
        return normalized

    # -----------------------------------------------------------------------
    # Portfolio Context Assembly
    # -----------------------------------------------------------------------

    async def assemble_portfolio_context(self, user_id: str) -> PortfolioSummaryContext:
        """Assemble read-only portfolio context and concentration analytics."""
        uid = self.normalize_user_id(user_id)
        try:
            portfolios_raw = await self.portfolio_service.list_portfolios(uid)
        except Exception as exc:
            logger.warning("Portfolio listing failed (%s).", type(exc).__name__)
            return PortfolioSummaryContext(
                has_portfolio=False,
                portfolios_count=0,
                total_portfolio_value=ZERO_DECIMAL,
                total_cost=ZERO_DECIMAL,
                total_gain_loss=ZERO_DECIMAL,
                total_gain_loss_pct=0.0,
                portfolios=[],
                status="UNAVAILABLE",
                data_status="UNAVAILABLE",
                notes=["Portfolio data is temporarily unavailable."],
            )

        if not portfolios_raw:
            return PortfolioSummaryContext(
                has_portfolio=False,
                portfolios_count=0,
                total_portfolio_value=ZERO_DECIMAL,
                total_cost=ZERO_DECIMAL,
                total_gain_loss=ZERO_DECIMAL,
                total_gain_loss_pct=0.0,
                portfolios=[],
                status="EMPTY",
                data_status=None,
                notes=["No portfolios found for user."],
            )

        portfolio_items: List[PortfolioContextItem] = []
        overall_value = ZERO_DECIMAL
        overall_cost = ZERO_DECIMAL
        overall_gain = ZERO_DECIMAL
        notes: List[str] = []
        any_failure = False
        all_portfolios_failed = True

        for p in portfolios_raw:
            pid = p.portfolio_id
            holdings_failed = False
            try:
                holdings = await self.portfolio_service.list_holdings(pid, uid)
            except Exception as exc:
                logger.warning("Portfolio holdings lookup failed (%s).", type(exc).__name__)
                holdings = None
                holdings_failed = True
                any_failure = True
                notes.append("Holdings are temporarily unavailable for one or more portfolios.")

            summary_failed = False
            try:
                summary = await self.portfolio_service.get_portfolio_summary(pid, uid)
                asset_alloc = [
                    AllocationBreakdown(
                        category=item.category,
                        value=_to_decimal(item.value),
                        percentage=round(float(item.percentage), 2),
                    )
                    for item in summary.asset_allocation
                ]
                sector_alloc = [
                    AllocationBreakdown(
                        category=item.category,
                        value=_to_decimal(item.value),
                        percentage=round(float(item.percentage), 2),
                    )
                    for item in summary.sector_allocation
                ]
                total_val = _to_decimal(summary.total_value)
                total_cst = _to_decimal(summary.total_cost)
                gain_loss = _to_decimal(summary.total_gain_loss)
                gain_pct = round(float(summary.total_gain_loss_pct), 2)
                raw_data_status = getattr(summary, "data_status", "LIVE")
                port_quote_source = getattr(summary, "quote_source", None)
                port_quote_timestamp = getattr(summary, "quote_timestamp", None)
            except Exception:
                summary_failed = True
                any_failure = True
                asset_alloc = []
                sector_alloc = []
                total_val = _to_decimal(getattr(p, "total_value", ZERO_DECIMAL))
                total_cst = _to_decimal(getattr(p, "total_cost", ZERO_DECIMAL))
                gain_loss = _to_decimal(getattr(p, "total_gain_loss", ZERO_DECIMAL))
                gain_pct = round(float(getattr(p, "total_gain_loss_pct", 0.0)), 2)
                raw_data_status = "UNAVAILABLE"
                port_quote_source = None
                port_quote_timestamp = None
                notes.append(
                    "Stored portfolio totals are shown because a summary could not refresh."
                )

            if not holdings_failed or not summary_failed:
                all_portfolios_failed = False

            # Extract holdings metadata and compute analytics
            safe_holdings = holdings if holdings is not None else []
            has_stale_quote = False
            extracted_sources = set()
            extracted_timestamps = []

            for h in safe_holdings:
                h_source = getattr(h, "quote_source", None)
                h_ts = getattr(h, "quote_timestamp", None)
                if h_source:
                    extracted_sources.add(str(h_source))
                if h_ts is not None:
                    extracted_timestamps.append(h_ts)
                if getattr(h, "is_stale", False):
                    has_stale_quote = True

            # Determine port_quote_source if not on summary
            if not port_quote_source and extracted_sources:
                port_quote_source = (
                    list(extracted_sources)[0]
                    if len(extracted_sources) == 1
                    else ", ".join(sorted(extracted_sources))
                )

            # Determine port_quote_timestamp if not on summary
            if port_quote_timestamp is None and extracted_timestamps:
                port_quote_timestamp = max(extracted_timestamps)

            # Determine port_data_status
            if holdings_failed or summary_failed:
                port_data_status = "UNAVAILABLE"
            else:
                port_data_status = str(raw_data_status)
                if has_stale_quote and port_data_status == "LIVE":
                    port_data_status = "DELAYED"
                if (
                    port_quote_source
                    and "yfinance" in port_quote_source.lower()
                    and port_data_status == "LIVE"
                ):
                    port_data_status = "DELAYED"
                if port_data_status == "LIVE" and (
                    not port_quote_source or port_quote_timestamp is None
                ):
                    port_data_status = "UNAVAILABLE"

            # Run deterministic S3-PA01 analytics over current holdings snapshot
            holdings_for_analytics = [
                {
                    "symbol": str(h.symbol).strip().upper(),
                    "quantity": float(h.quantity),
                    "current_value": float(h.current_value),
                }
                for h in safe_holdings
                if float(h.quantity) > 0 and float(h.current_value) >= 0
            ]

            if holdings_for_analytics:
                analytics_raw = calculate_portfolio_analytics(
                    portfolio_id=pid,
                    holdings=holdings_for_analytics,
                    top_n=5,
                )
                analytics_ctx = PortfolioAnalyticsContext(
                    status=analytics_raw.get("status", "INSUFFICIENT_DATA"),
                    observation_count=analytics_raw.get("observation_count", 0),
                    returns=analytics_raw.get("returns", {}),
                    annualized_volatility=analytics_raw.get("annualized_volatility"),
                    sharpe_ratio=analytics_raw.get("sharpe_ratio"),
                    beta=analytics_raw.get("beta"),
                    value_at_risk=analytics_raw.get("value_at_risk", {}),
                    hhi=analytics_raw.get("hhi"),
                    top_holdings=analytics_raw.get("top_holdings", []),
                    limitations=analytics_raw.get("limitations", []),
                )
            else:
                limitations = (
                    ["Holdings retrieval failed for this portfolio."]
                    if holdings_failed
                    else ["Portfolio has no active holdings."]
                )
                analytics_ctx = PortfolioAnalyticsContext(
                    status="INSUFFICIENT_DATA",
                    observation_count=0,
                    returns={"cumulative": None, "annualized": None, "daily_mean": None},
                    annualized_volatility=None,
                    sharpe_ratio=None,
                    beta=None,
                    value_at_risk={
                        "historical": None,
                        "parametric": None,
                        "confidence_level": 0.95,
                        "horizon_days": 1,
                    },
                    hhi=None,
                    top_holdings=[],
                    limitations=limitations,
                )

            # Build typed top holdings sorted by current_value
            sorted_holdings = sorted(
                safe_holdings,
                key=lambda h: float(h.current_value),
                reverse=True,
            )
            top_holdings_ctx: List[PortfolioHoldingContext] = []
            for h in sorted_holdings[:5]:
                h_val = _to_decimal(h.current_value)
                h_weight = (
                    round(float((h_val / total_val) * Decimal("100.0")), 2)
                    if total_val > ZERO_DECIMAL
                    else 0.0
                )
                h_ac = (
                    h.asset_class.value if hasattr(h.asset_class, "value") else str(h.asset_class)
                )
                h_holding_source = getattr(h, "quote_source", None) or port_quote_source
                h_holding_ts = getattr(h, "quote_timestamp", None) or port_quote_timestamp
                h_holding_status = port_data_status
                if getattr(h, "is_stale", False) and h_holding_status == "LIVE":
                    h_holding_status = "DELAYED"
                if (
                    h_holding_source
                    and "yfinance" in h_holding_source.lower()
                    and h_holding_status == "LIVE"
                ):
                    h_holding_status = "DELAYED"
                if h_holding_status == "LIVE" and (not h_holding_source or h_holding_ts is None):
                    h_holding_status = "UNAVAILABLE"

                top_holdings_ctx.append(
                    PortfolioHoldingContext(
                        symbol=str(h.symbol).strip().upper(),
                        name=getattr(h, "name", None) or str(h.symbol).strip().upper(),
                        quantity=_to_quantity_decimal(h.quantity),
                        current_value=h_val,
                        weight_pct=h_weight,
                        asset_class=h_ac,
                        sector=getattr(h, "sector", None),
                        quote_source=h_holding_source,
                        quote_timestamp=h_holding_ts,
                        data_status=h_holding_status,
                    )
                )

            item = PortfolioContextItem(
                portfolio_id=pid,
                name=p.name,
                portfolio_type=p.portfolio_type,
                currency=p.currency,
                total_value=total_val,
                total_cost=total_cst,
                total_gain_loss=gain_loss,
                total_gain_loss_pct=gain_pct,
                holdings_count=len(safe_holdings),
                top_holdings=top_holdings_ctx,
                asset_allocation=asset_alloc,
                sector_allocation=sector_alloc,
                analytics=analytics_ctx,
                data_status=port_data_status,
                quote_source=port_quote_source,
                quote_timestamp=port_quote_timestamp,
            )
            portfolio_items.append(item)
            overall_value += total_val
            overall_cost += total_cst
            overall_gain += gain_loss

        overall_gain_pct = (
            round(float((overall_gain / overall_cost) * Decimal("100.0")), 2)
            if overall_cost > ZERO_DECIMAL
            else 0.0
        )

        # Aggregate status:
        if all_portfolios_failed:
            portfolio_status = "UNAVAILABLE"
        elif any_failure:
            portfolio_status = "PARTIAL"
        else:
            portfolio_status = "AVAILABLE"

        # Aggregate data_status:
        all_data_statuses = [item.data_status for item in portfolio_items if item.data_status]
        if not all_data_statuses or any(s == "UNAVAILABLE" for s in all_data_statuses):
            aggregate_data_status = "UNAVAILABLE"
        elif any(s == "DELAYED" for s in all_data_statuses):
            aggregate_data_status = "DELAYED"
        elif any(s == "CACHED" for s in all_data_statuses):
            aggregate_data_status = "CACHED"
        elif all(s == "LIVE" for s in all_data_statuses):
            aggregate_data_status = "LIVE"
        else:
            aggregate_data_status = all_data_statuses[0]

        # Aggregate quote sources & timestamps
        all_sources = {item.quote_source for item in portfolio_items if item.quote_source}
        aggregate_source = (
            list(all_sources)[0]
            if len(all_sources) == 1
            else (", ".join(sorted(all_sources)) if all_sources else None)
        )
        if (
            aggregate_source
            and "yfinance" in aggregate_source.lower()
            and aggregate_data_status == "LIVE"
        ):
            aggregate_data_status = "DELAYED"

        all_ts = [
            item.quote_timestamp for item in portfolio_items if item.quote_timestamp is not None
        ]
        aggregate_ts = max(all_ts) if all_ts else None

        if aggregate_data_status == "LIVE" and (not aggregate_source or aggregate_ts is None):
            aggregate_data_status = "UNAVAILABLE"

        return PortfolioSummaryContext(
            has_portfolio=True,
            portfolios_count=len(portfolio_items),
            total_portfolio_value=overall_value,
            total_cost=overall_cost,
            total_gain_loss=overall_gain,
            total_gain_loss_pct=overall_gain_pct,
            portfolios=portfolio_items,
            status=portfolio_status,
            data_status=aggregate_data_status,
            quote_source=aggregate_source,
            quote_timestamp=aggregate_ts,
            notes=notes,
        )

    # -----------------------------------------------------------------------
    # Goal Context Assembly
    # -----------------------------------------------------------------------

    def assemble_goal_context(
        self,
        user_id: str,
        as_of_date: Optional[Union[date, str]] = None,
    ) -> GoalSummaryContext:
        """Assemble read-only goal progress context and documented annuity math."""
        uid = self.normalize_user_id(user_id)
        if as_of_date is not None:
            parse_iso_date(as_of_date, "as_of_date")
        try:
            goals_raw = self.goal_service.list_goals(uid)
        except Exception as exc:
            logger.warning("Goal listing failed (%s).", type(exc).__name__)
            return GoalSummaryContext(
                has_goals=False,
                goals_count=0,
                completed_goals_count=0,
                on_track_goals_count=0,
                total_target_amount=ZERO_DECIMAL,
                total_current_amount=ZERO_DECIMAL,
                overall_progress_pct=ZERO_DECIMAL,
                goals=[],
                status="UNAVAILABLE",
                notes=["Goal data is temporarily unavailable."],
            )

        if not goals_raw:
            return GoalSummaryContext(
                has_goals=False,
                goals_count=0,
                completed_goals_count=0,
                on_track_goals_count=0,
                total_target_amount=ZERO_DECIMAL,
                total_current_amount=ZERO_DECIMAL,
                overall_progress_pct=ZERO_DECIMAL,
                goals=[],
                status="EMPTY",
                notes=["No financial goals found for user."],
            )

        goal_items: List[GoalContextItem] = []
        total_target = ZERO_DECIMAL
        total_current = ZERO_DECIMAL
        completed_count = 0
        on_track_count = 0

        try:
            for goal in goals_raw:
                contributions = self.goal_service.list_contributions(uid, goal.goal_id) or []
                progress = self.goal_service.calculate_goal_progress(
                    goal, contributions, as_of_date=as_of_date
                )

                item = GoalContextItem(
                    goal_id=goal.goal_id,
                    title=goal.title,
                    target_amount=goal.target_amount,
                    current_amount=goal.current_amount,
                    progress_pct=progress.progress_pct,
                    remaining_amount=progress.remaining_amount,
                    surplus_amount=progress.surplus_amount,
                    target_date=goal.target_date,
                    horizon_years=goal.horizon_years,
                    months_remaining=progress.months_remaining,
                    is_completed=progress.is_completed,
                    is_overdue=progress.is_overdue,
                    is_on_track=progress.is_on_track,
                    configured_monthly_contribution=goal.monthly_contribution,
                    expected_annual_return_pct=goal.expected_annual_return_pct,
                    required_monthly_contribution=progress.required_monthly_contribution,
                    monthly_contribution_gap=progress.monthly_contribution_gap,
                    total_contributed=progress.total_contributed,
                    contributions_count=progress.contributions_count,
                    last_contribution_date=progress.last_contribution_date,
                )
                goal_items.append(item)
                total_target += goal.target_amount
                total_current += goal.current_amount
                if progress.is_completed:
                    completed_count += 1
                if progress.is_on_track:
                    on_track_count += 1
        except Exception as exc:
            logger.warning("Goal progress assembly failed (%s).", type(exc).__name__)
            return GoalSummaryContext(
                has_goals=False,
                goals_count=0,
                completed_goals_count=0,
                on_track_goals_count=0,
                total_target_amount=ZERO_DECIMAL,
                total_current_amount=ZERO_DECIMAL,
                overall_progress_pct=ZERO_DECIMAL,
                goals=[],
                status="UNAVAILABLE",
                notes=["Goal progress is temporarily unavailable."],
            )

        overall_pct = (
            min(
                HUNDRED_DECIMAL,
                max(
                    ZERO_DECIMAL,
                    ((total_current / total_target) * Decimal("100.00")).quantize(
                        CENT, rounding=ROUND_HALF_UP
                    ),
                ),
            )
            if total_target > ZERO_DECIMAL
            else HUNDRED_DECIMAL
        )

        return GoalSummaryContext(
            has_goals=True,
            goals_count=len(goal_items),
            completed_goals_count=completed_count,
            on_track_goals_count=on_track_count,
            total_target_amount=total_target,
            total_current_amount=total_current,
            overall_progress_pct=overall_pct,
            goals=goal_items,
            status="AVAILABLE",
            notes=[],
        )

    # -----------------------------------------------------------------------
    # Risk Context Assembly
    # -----------------------------------------------------------------------

    def assemble_risk_context(self, user_id: str) -> RiskSummaryContext:
        """Assemble read-only risk score and deterministic profile category."""
        uid = self.normalize_user_id(user_id)

        # 1. Check a custom risk provider if injected.
        if self._custom_risk_provider is not None:
            try:
                res = self._custom_risk_provider(uid)
                if res is not None:
                    if not isinstance(res, Mapping):
                        raise ValueError("Risk provider result must be an object.")
                    if res:
                        return _risk_context_from_assessment(
                            res,
                            [
                                "Deterministic rule-based risk scoring.",
                                "Educational categorization only; not personal advice.",
                            ],
                        )
            except Exception as exc:
                logger.warning("Risk provider failed (%s).", type(exc).__name__)
                return RiskSummaryContext(
                    has_assessment=False,
                    status="UNAVAILABLE",
                    assumptions_and_limitations=["Risk assessment is temporarily unavailable."],
                )

        # 2. Check the latest owner-scoped questionnaire assessment.
        risk_lookup_failed = False
        try:
            latest = self.risk_repository.get_latest_assessment(uid)
            if latest is not None:
                if not isinstance(latest, Mapping):
                    raise ValueError("Risk repository returned an invalid assessment.")
                return _risk_context_from_assessment(
                    latest,
                    [
                        "Deterministic 50/50 willingness and capacity weighting.",
                        "Educational risk profiling only; not regulated personal advice.",
                    ],
                )
        except Exception as exc:
            risk_lookup_failed = True
            logger.warning("Risk assessment lookup failed (%s).", type(exc).__name__)

        # 3. Check the user's stored profile as a limited fallback.
        user_lookup_failed = False
        try:
            user_int_id = int(uid) if uid.isdigit() else None
            if user_int_id is not None:
                user_model = self.user_repository.get_profile(user_int_id)
                if user_model and user_model.risk_profile:
                    if not isinstance(user_model.risk_profile, str):
                        raise ValueError("User risk profile must be a string.")
                    risk_category = user_model.risk_profile.strip()
                    if not risk_category:
                        raise ValueError("User risk profile must not be empty.")
                    limitations = ["Static educational risk category from user profile."]
                    if risk_lookup_failed:
                        limitations.append(
                            "The latest questionnaire assessment could not be loaded."
                        )
                    return RiskSummaryContext(
                        has_assessment=True,
                        risk_score=None,
                        risk_category=risk_category,
                        status="ASSESSED",
                        assumptions_and_limitations=limitations,
                    )
        except Exception as exc:
            user_lookup_failed = True
            logger.warning("User risk-profile lookup failed (%s).", type(exc).__name__)

        if risk_lookup_failed or user_lookup_failed:
            return RiskSummaryContext(
                has_assessment=False,
                status="UNAVAILABLE",
                assumptions_and_limitations=[
                    "Risk assessment status could not be verified from available records."
                ],
            )

        # 4. Default: User has not completed risk assessment
        return RiskSummaryContext(
            has_assessment=False,
            risk_score=None,
            risk_category=None,
            dimension_scores=None,
            questionnaire_version=None,
            status="NOT_ASSESSED",
            assumptions_and_limitations=[
                "User has not completed the active risk questionnaire.",
                "Risk scoring cannot be estimated or fabricated by AI.",
            ],
        )

    # -----------------------------------------------------------------------
    # Root AI Context Assembly
    # -----------------------------------------------------------------------

    async def assemble_ai_context(
        self,
        principal_or_id: Union[str, Principal],
        as_of_date: Optional[Union[date, str]] = None,
    ) -> UserAIContext:
        """
        Assemble the complete read-only context across Portfolio, Goals, and Risk.
        Strictly user-scoped and guaranteed to have zero write side-effects.
        """
        user_id = self.normalize_user_id(principal_or_id)
        if as_of_date is not None:
            parse_iso_date(as_of_date, "as_of_date")
        as_of_ts = datetime.now(timezone.utc)

        portfolio_result, goal_result, risk_result = await asyncio.gather(
            self.assemble_portfolio_context(user_id),
            asyncio.to_thread(self.assemble_goal_context, user_id, as_of_date),
            asyncio.to_thread(self.assemble_risk_context, user_id),
            return_exceptions=True,
        )

        if isinstance(portfolio_result, asyncio.CancelledError):
            raise portfolio_result
        if isinstance(portfolio_result, BaseException):
            if not isinstance(portfolio_result, Exception):
                raise portfolio_result
            logger.warning(
                "Portfolio context assembly failed (%s).", type(portfolio_result).__name__
            )
            portfolio_ctx = PortfolioSummaryContext(
                has_portfolio=False,
                portfolios_count=0,
                total_portfolio_value=ZERO_DECIMAL,
                total_cost=ZERO_DECIMAL,
                total_gain_loss=ZERO_DECIMAL,
                total_gain_loss_pct=0.0,
                status="UNAVAILABLE",
                data_status="UNAVAILABLE",
                notes=["Portfolio context is temporarily unavailable."],
            )
        else:
            portfolio_ctx = portfolio_result

        if isinstance(goal_result, asyncio.CancelledError):
            raise goal_result
        if isinstance(goal_result, BaseException):
            if not isinstance(goal_result, Exception):
                raise goal_result
            logger.warning("Goal context assembly failed (%s).", type(goal_result).__name__)
            goal_ctx = GoalSummaryContext(
                has_goals=False,
                goals_count=0,
                completed_goals_count=0,
                on_track_goals_count=0,
                total_target_amount=ZERO_DECIMAL,
                total_current_amount=ZERO_DECIMAL,
                overall_progress_pct=ZERO_DECIMAL,
                status="UNAVAILABLE",
                notes=["Goal context is temporarily unavailable."],
            )
        else:
            goal_ctx = goal_result

        if isinstance(risk_result, asyncio.CancelledError):
            raise risk_result
        if isinstance(risk_result, BaseException):
            if not isinstance(risk_result, Exception):
                raise risk_result
            logger.warning("Risk context assembly failed (%s).", type(risk_result).__name__)
            risk_ctx = RiskSummaryContext(
                has_assessment=False,
                status="UNAVAILABLE",
                assumptions_and_limitations=["Risk context is temporarily unavailable."],
            )
        else:
            risk_ctx = risk_result

        has_all = (
            portfolio_ctx.has_portfolio
            and portfolio_ctx.status == "AVAILABLE"
            and goal_ctx.has_goals
            and goal_ctx.status == "AVAILABLE"
            and risk_ctx.has_assessment
            and risk_ctx.status == "ASSESSED"
        )
        has_none = (
            portfolio_ctx.status == "EMPTY"
            and goal_ctx.status == "EMPTY"
            and risk_ctx.status == "NOT_ASSESSED"
        )
        if has_all:
            overall_status = "COMPLETE"
        elif has_none:
            overall_status = "EMPTY"
        else:
            overall_status = "PARTIAL"

        user_data_status = portfolio_ctx.data_status
        if user_data_status == "LIVE" and (
            not portfolio_ctx.quote_source or portfolio_ctx.quote_timestamp is None
        ):
            user_data_status = "UNAVAILABLE"

        return UserAIContext(
            user_id=user_id,
            as_of=as_of_ts,
            portfolio=portfolio_ctx,
            goals=goal_ctx,
            risk=risk_ctx,
            overall_status=overall_status,
            data_status=user_data_status,
            quote_source=portfolio_ctx.quote_source,
            quote_timestamp=portfolio_ctx.quote_timestamp,
        )


# Global singleton service
ai_context_service = AIContextService()


def get_ai_context_service() -> AIContextService:
    """FastAPI / dependency-injection factory returning the canonical read-only service."""
    return ai_context_service


__all__ = [
    "AIContextService",
    "ai_context_service",
    "get_ai_context_service",
    "PortfolioHoldingContext",
    "PortfolioAnalyticsContext",
    "PortfolioContextItem",
    "PortfolioSummaryContext",
    "GoalContextItem",
    "GoalSummaryContext",
    "RiskSummaryContext",
    "UserAIContext",
    "EDUCATIONAL_BOUNDARY_DISCLAIMER",
    "RISK_EDUCATIONAL_DISCLAIMER",
]
