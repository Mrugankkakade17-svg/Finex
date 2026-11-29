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
ZERO_DECIMAL = Decimal("0.00")
HUNDRED_DECIMAL = Decimal("100.00")
logger = logging.getLogger(__name__)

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
    quantity: float
    current_value: float
    weight_pct: Optional[float] = None
    asset_class: Optional[str] = None
    sector: Optional[str] = None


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
    value: float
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
    total_value: float
    total_cost: float
    total_gain_loss: float
    total_gain_loss_pct: float
    holdings_count: int
    top_holdings: List[PortfolioHoldingContext] = Field(default_factory=list)
    asset_allocation: List[AllocationBreakdown] = Field(default_factory=list)
    sector_allocation: List[AllocationBreakdown] = Field(default_factory=list)
    analytics: PortfolioAnalyticsContext


class PortfolioSummaryContext(BaseModel):
    """Aggregated portfolio summary context for the authenticated user."""

    model_config = ConfigDict(extra="forbid")

    has_portfolio: bool
    portfolios_count: int
    total_portfolio_value: float
    total_cost: float
    total_gain_loss: float
    total_gain_loss_pct: float
    portfolios: List[PortfolioContextItem] = Field(default_factory=list)
    status: str = Field(..., description="AVAILABLE, EMPTY, or UNAVAILABLE")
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
                total_portfolio_value=0.0,
                total_cost=0.0,
                total_gain_loss=0.0,
                total_gain_loss_pct=0.0,
                portfolios=[],
                status="UNAVAILABLE",
                notes=["Portfolio data is temporarily unavailable."],
            )

        if not portfolios_raw:
            return PortfolioSummaryContext(
                has_portfolio=False,
                portfolios_count=0,
                total_portfolio_value=0.0,
                total_cost=0.0,
                total_gain_loss=0.0,
                total_gain_loss_pct=0.0,
                portfolios=[],
                status="EMPTY",
                notes=["No portfolios found for user."],
            )

        portfolio_items: List[PortfolioContextItem] = []
        overall_value = 0.0
        overall_cost = 0.0
        overall_gain = 0.0
        notes: List[str] = []

        for p in portfolios_raw:
            pid = p.portfolio_id
            try:
                holdings = await self.portfolio_service.list_holdings(pid, uid)
            except Exception as exc:
                logger.warning("Portfolio holdings lookup failed (%s).", type(exc).__name__)
                holdings = []
                notes.append("Holdings are temporarily unavailable for one or more portfolios.")

            try:
                summary = await self.portfolio_service.get_portfolio_summary(pid, uid)
                asset_alloc = [
                    AllocationBreakdown(
                        category=item.category,
                        value=round(float(item.value), 2),
                        percentage=round(float(item.percentage), 2),
                    )
                    for item in summary.asset_allocation
                ]
                sector_alloc = [
                    AllocationBreakdown(
                        category=item.category,
                        value=round(float(item.value), 2),
                        percentage=round(float(item.percentage), 2),
                    )
                    for item in summary.sector_allocation
                ]
                total_val = summary.total_value
                total_cst = summary.total_cost
                gain_loss = summary.total_gain_loss
                gain_pct = summary.total_gain_loss_pct
            except Exception:
                asset_alloc = []
                sector_alloc = []
                total_val = p.total_value
                total_cst = p.total_cost
                gain_loss = p.total_gain_loss
                gain_pct = p.total_gain_loss_pct
                notes.append(
                    "Stored portfolio totals are shown because a summary could not refresh."
                )

            # Run deterministic S3-PA01 analytics over current holdings snapshot
            holdings_for_analytics = [
                {
                    "symbol": str(h.symbol).strip().upper(),
                    "quantity": float(h.quantity),
                    "current_value": float(h.current_value),
                }
                for h in holdings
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
                    limitations=["Portfolio has no active holdings."],
                )

            # Build typed top holdings sorted by current_value
            sorted_holdings = sorted(
                holdings,
                key=lambda h: float(h.current_value),
                reverse=True,
            )
            top_holdings_ctx: List[PortfolioHoldingContext] = []
            for h in sorted_holdings[:5]:
                h_val = round(float(h.current_value), 2)
                h_weight = round((h_val / total_val) * 100.0, 2) if total_val > 0 else 0.0
                h_ac = (
                    h.asset_class.value if hasattr(h.asset_class, "value") else str(h.asset_class)
                )
                top_holdings_ctx.append(
                    PortfolioHoldingContext(
                        symbol=str(h.symbol).strip().upper(),
                        name=getattr(h, "name", None) or str(h.symbol).strip().upper(),
                        quantity=round(float(h.quantity), 4),
                        current_value=h_val,
                        weight_pct=h_weight,
                        asset_class=h_ac,
                        sector=h.sector,
                    )
                )

            item = PortfolioContextItem(
                portfolio_id=pid,
                name=p.name,
                portfolio_type=p.portfolio_type,
                currency=p.currency,
                total_value=round(total_val, 2),
                total_cost=round(total_cst, 2),
                total_gain_loss=round(gain_loss, 2),
                total_gain_loss_pct=round(gain_pct, 2),
                holdings_count=len(holdings),
                top_holdings=top_holdings_ctx,
                asset_allocation=asset_alloc,
                sector_allocation=sector_alloc,
                analytics=analytics_ctx,
            )
            portfolio_items.append(item)
            overall_value += total_val
            overall_cost += total_cst
            overall_gain += gain_loss

        overall_gain_pct = (
            round((overall_gain / overall_cost) * 100.0, 2) if overall_cost > 0 else 0.0
        )

        return PortfolioSummaryContext(
            has_portfolio=True,
            portfolios_count=len(portfolio_items),
            total_portfolio_value=round(overall_value, 2),
            total_cost=round(overall_cost, 2),
            total_gain_loss=round(overall_gain, 2),
            total_gain_loss_pct=overall_gain_pct,
            portfolios=portfolio_items,
            status="AVAILABLE",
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
                total_portfolio_value=0.0,
                total_cost=0.0,
                total_gain_loss=0.0,
                total_gain_loss_pct=0.0,
                status="UNAVAILABLE",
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

        has_all = portfolio_ctx.has_portfolio and goal_ctx.has_goals and risk_ctx.has_assessment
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

        return UserAIContext(
            user_id=user_id,
            as_of=as_of_ts,
            portfolio=portfolio_ctx,
            goals=goal_ctx,
            risk=risk_ctx,
            overall_status=overall_status,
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
