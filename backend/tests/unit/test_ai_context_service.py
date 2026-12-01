"""Unit and security isolation tests for S5-LI01: Read-only AI Context Service.

Verifies:
1. Multi-tenant isolation: strictly scoped to Principal.user_id; zero cross-user leakage.
2. Read-only invariant: zero write/mutation operations; pure read-only orchestration.
3. Portfolio context assembly: single & multi-portfolio aggregation, S3-PA01 analytics,
   breakdowns, rounding to 2 decimals, empty state.
4. Goal context assembly: S3-LI02 annuity math parity, progress, gap, assumptions statement,
   empty state.
5. Risk context assembly: assessment scoring, user model fallback, unassessed state.
6. Full AI context assembly: overall status, disclaimer, UTC timestamp, Principal vs str input.
7. Graceful degradation: handles repository errors without crashing.
"""

from __future__ import annotations

import asyncio
import threading
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, List, Optional
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.auth.principal import Principal
from app.models.user import UserModel
from app.repositories.risk_repository import RiskRepository
from app.schemas.portfolio import (
    AllocationItem,
    AssetClass,
    HoldingResponse,
    PortfolioResponse,
    PortfolioSummaryResponse,
    PortfolioType,
)
from app.schemas.sprint4_paper_goals import (
    GoalContributionResponse,
    GoalProgressResponse,
    GoalResponse,
)
from app.services.ai_context_service import (
    EDUCATIONAL_BOUNDARY_DISCLAIMER,
    AIContextService,
    UserAIContext,
    _default_returns,
    _default_var,
    _risk_context_from_assessment,
    _to_decimal,
    _to_quantity_decimal,
    get_ai_context_service,
)

# ---------------------------------------------------------------------------
# Test Fixtures & Factories
# ---------------------------------------------------------------------------


def _make_principal(user_id: str = "usr_alice_123") -> Principal:
    return Principal(
        user_id=user_id,
        roles=["user"],
    )


def _make_sample_portfolio(
    portfolio_id: str = "port_1",
    user_id: str = "usr_alice_123",
    name: str = "Growth Core",
    total_value: float = 12500.50,
    total_cost: float = 10000.00,
    total_gain_loss: float = 2500.50,
    total_gain_loss_pct: float = 25.01,
    holdings_count: int = 2,
) -> PortfolioResponse:
    return PortfolioResponse(
        portfolio_id=portfolio_id,
        user_id=user_id,
        name=name,
        portfolio_type=PortfolioType.GROWTH,
        currency="USD",
        total_value=total_value,
        total_cost=total_cost,
        total_gain_loss=total_gain_loss,
        total_gain_loss_pct=total_gain_loss_pct,
        holdings_count=holdings_count,
        created_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
        updated_at=datetime(2025, 6, 1, tzinfo=timezone.utc),
    )


def _make_sample_holdings(
    portfolio_id: str = "port_1", user_id: str = "usr_alice_123"
) -> List[HoldingResponse]:
    return [
        HoldingResponse(
            holding_id="hld_1",
            portfolio_id=portfolio_id,
            user_id=user_id,
            symbol="AAPL",
            asset_class=AssetClass.EQUITY,
            sector="Technology",
            quantity=50.0,
            avg_buy_price=150.00,
            current_price=180.00,
            current_value=9000.00,
            total_cost=7500.00,
            unrealized_gain_loss=1500.00,
            unrealized_gain_loss_pct=20.00,
            weight_pct=72.00,
        ),
        HoldingResponse(
            holding_id="hld_2",
            portfolio_id=portfolio_id,
            user_id=user_id,
            symbol="BND",
            asset_class=AssetClass.FIXED_INCOME,
            sector="Bonds",
            quantity=50.0,
            avg_buy_price=50.00,
            current_price=70.01,
            current_value=3500.50,
            total_cost=2500.00,
            unrealized_gain_loss=1000.50,
            unrealized_gain_loss_pct=40.02,
            weight_pct=28.00,
        ),
    ]


def _make_sample_portfolio_summary(
    portfolio_id: str = "port_1",
    total_value: float = 12500.50,
    total_cost: float = 10000.00,
) -> PortfolioSummaryResponse:
    gain_loss = total_value - total_cost
    gain_loss_pct = (gain_loss / total_cost * 100.0) if total_cost > 0 else 0.0
    return PortfolioSummaryResponse(
        portfolio_id=portfolio_id,
        name="Growth Core",
        currency="USD",
        total_value=total_value,
        total_cost=total_cost,
        total_gain_loss=round(gain_loss, 2),
        total_gain_loss_pct=round(gain_loss_pct, 2),
        holdings_count=2,
        data_status="LIVE",
        asset_allocation=[
            AllocationItem(category="EQUITY", value=9000.00, percentage=72.00),
            AllocationItem(category="FIXED_INCOME", value=3500.50, percentage=28.00),
        ],
        sector_allocation=[
            AllocationItem(category="Technology", value=9000.00, percentage=72.00),
            AllocationItem(category="Bonds", value=3500.50, percentage=28.00),
        ],
        top_performers=[],
    )


def _make_sample_goal(
    goal_id: str = "goal_1",
    title: str = "House Down Payment",
    target_amount: Decimal = Decimal("50000.00"),
    current_amount: Decimal = Decimal("15000.00"),
    horizon_years: int = 3,
    monthly_contribution: Decimal = Decimal("1000.00"),
    is_on_track: bool = True,
    target_date: Optional[date] = date(2028, 6, 1),
) -> GoalResponse:
    return GoalResponse(
        goal_id=goal_id,
        title=title,
        target_amount=target_amount,
        current_amount=current_amount,
        horizon_years=horizon_years,
        monthly_contribution=monthly_contribution,
        expected_annual_return_pct=Decimal("5.0"),
        projected_final_amount=Decimal("54000.00"),
        shortfall_or_surplus=Decimal("4000.00"),
        is_on_track=is_on_track,
        projections=[],
        target_date=target_date,
    )


def _make_sample_goal_progress(
    goal_id: str = "goal_1",
    title: str = "House Down Payment",
    target_amount: Decimal = Decimal("50000.00"),
    current_amount: Decimal = Decimal("15000.00"),
    is_on_track: bool = True,
    target_date: Optional[date] = date(2028, 6, 1),
) -> GoalProgressResponse:
    gap = target_amount - current_amount
    pct = (
        (current_amount / target_amount * Decimal("100.0")).quantize(Decimal("0.01"))
        if target_amount > Decimal("0.00")
        else Decimal("100.00")
    )
    return GoalProgressResponse(
        goal_id=goal_id,
        title=title,
        target_amount=target_amount,
        current_amount=current_amount,
        remaining_amount=max(Decimal("0.00"), gap),
        surplus_amount=max(Decimal("0.00"), -gap),
        progress_pct=pct,
        total_contributed=Decimal("12000.00"),
        contributions_count=12,
        last_contribution_date=date(2025, 5, 1),
        as_of_date=date(2025, 5, 15),
        target_date=target_date,
        horizon_years=3,
        months_remaining=36,
        is_overdue=False,
        is_completed=False,
        configured_monthly_contribution=Decimal("1000.00"),
        expected_annual_return_pct=Decimal("5.0"),
        required_monthly_contribution=Decimal("850.25"),
        monthly_contribution_gap=Decimal("0.00"),
        is_on_track=is_on_track,
        formula_summary="Annuity-due beginning of month compounding",
        assumptions_statement="Deterministic model based on constant monthly compounding.",
    )


def _mock_risk_repository(
    assessments: Optional[List[dict[str, Any]]] = None,
) -> MagicMock:
    repository = MagicMock()
    scoped_assessments = assessments or []
    repository.get_latest_assessment = MagicMock(
        side_effect=lambda user_id: max(
            (
                assessment
                for assessment in scoped_assessments
                if str(assessment.get("user_id")) == str(user_id)
            ),
            key=lambda assessment: assessment.get("assessment_id", 0),
            default=None,
        )
    )
    return repository


# ---------------------------------------------------------------------------
# Test Suite: AIContextService
# ---------------------------------------------------------------------------


class TestAIContextServiceMultiTenantIsolation:
    """Security tests verifying strict multi-tenant boundary.

    Zero cross-user data leakage: User B must never observe User A's financial
    portfolios, goals, contributions, or risk scores under any circumstances.
    """

    @pytest.mark.asyncio
    async def test_user_isolation_between_distinct_principals(self) -> None:
        user_a_id = "usr_alice_aaa"
        user_b_id = "usr_bob_bbb"

        # Mock portfolios strictly partitioned by user_id
        portfolio_service_mock = MagicMock()

        async def mock_list_portfolios(uid: str) -> List[PortfolioResponse]:
            if uid == user_a_id:
                return [
                    _make_sample_portfolio("port_alice", user_a_id, "Alice Fund", 50000.0, 40000.0)
                ]
            elif uid == user_b_id:
                return [_make_sample_portfolio("port_bob", user_b_id, "Bob Fund", 1200.0, 1000.0)]
            return []

        async def mock_list_holdings(pid: str, uid: str) -> List[HoldingResponse]:
            if uid == user_a_id and pid == "port_alice":
                return _make_sample_holdings(pid)
            return []

        async def mock_get_summary(pid: str, uid: str) -> PortfolioSummaryResponse:
            if uid == user_a_id and pid == "port_alice":
                return _make_sample_portfolio_summary(pid, 50000.0, 40000.0)
            return _make_sample_portfolio_summary(pid, 1200.0, 1000.0)

        portfolio_service_mock.list_portfolios = AsyncMock(side_effect=mock_list_portfolios)
        portfolio_service_mock.list_holdings = AsyncMock(side_effect=mock_list_holdings)
        portfolio_service_mock.get_portfolio_summary = AsyncMock(side_effect=mock_get_summary)

        # Mock goals strictly partitioned by user_id
        goal_service_mock = MagicMock()

        def mock_list_goals(uid: str) -> List[GoalResponse]:
            if uid == user_a_id:
                return [_make_sample_goal("goal_alice", "Alice Goal", Decimal("100000.00"))]
            elif uid == user_b_id:
                return [_make_sample_goal("goal_bob", "Bob Goal", Decimal("5000.00"))]
            return []

        def mock_list_contribs(uid: str, goal_id: str) -> List[GoalContributionResponse]:
            return []

        def mock_calc_progress(
            goal: GoalResponse, contribs: Any, as_of_date: Any = None
        ) -> GoalProgressResponse:
            if goal.goal_id == "goal_alice":
                return _make_sample_goal_progress(
                    "goal_alice", "Alice Goal", Decimal("100000.00"), Decimal("20000.00")
                )
            return _make_sample_goal_progress(
                "goal_bob", "Bob Goal", Decimal("5000.00"), Decimal("1000.00")
            )

        goal_service_mock.list_goals = MagicMock(side_effect=mock_list_goals)
        goal_service_mock.list_contributions = MagicMock(side_effect=mock_list_contribs)
        goal_service_mock.calculate_goal_progress = MagicMock(side_effect=mock_calc_progress)

        # Mock risk strictly partitioned by user_id
        risk_repo_mock = _mock_risk_repository(
            [
                {
                    "assessment_id": 1,
                    "user_id": user_a_id,
                    "risk_profile": "AGGRESSIVE",
                    "score": 85.0,
                    "questionnaire_version": "v1",
                },
                {
                    "assessment_id": 2,
                    "user_id": user_b_id,
                    "risk_profile": "CONSERVATIVE",
                    "score": 30.0,
                    "questionnaire_version": "v1",
                },
            ]
        )

        user_repo_mock = MagicMock()
        service = AIContextService(
            portfolio_service=portfolio_service_mock,
            goal_service=goal_service_mock,
            risk_repository=risk_repo_mock,
            user_repository=user_repo_mock,
        )

        # Request context for Alice
        alice_principal = _make_principal(user_id=user_a_id)
        context_alice = await service.assemble_ai_context(alice_principal)

        assert context_alice.user_id == user_a_id
        assert context_alice.portfolio.portfolios_count == 1
        assert context_alice.portfolio.portfolios[0].portfolio_id == "port_alice"
        assert context_alice.portfolio.portfolios[0].name == "Alice Fund"
        assert context_alice.goals.goals_count == 1
        assert context_alice.goals.goals[0].goal_id == "goal_alice"
        assert context_alice.risk.risk_category == "AGGRESSIVE"
        assert context_alice.risk.risk_score == 85.0

        # Request context for Bob
        bob_principal = _make_principal(user_id=user_b_id)
        context_bob = await service.assemble_ai_context(bob_principal)

        assert context_bob.user_id == user_b_id
        assert context_bob.portfolio.portfolios_count == 1
        assert context_bob.portfolio.portfolios[0].portfolio_id == "port_bob"
        assert context_bob.portfolio.portfolios[0].name == "Bob Fund"
        assert context_bob.goals.goals_count == 1
        assert context_bob.goals.goals[0].goal_id == "goal_bob"
        assert context_bob.risk.risk_category == "CONSERVATIVE"
        assert context_bob.risk.risk_score == 30.0

        # Assert zero cross-leakage
        bob_json = context_bob.model_dump_json()
        assert user_a_id not in bob_json
        assert "Alice" not in bob_json
        assert "port_alice" not in bob_json
        assert "goal_alice" not in bob_json

        alice_json = context_alice.model_dump_json()
        assert user_b_id not in alice_json
        assert "Bob" not in alice_json
        assert "port_bob" not in alice_json
        assert "goal_bob" not in alice_json

    @pytest.mark.asyncio
    async def test_rejection_of_unauthenticated_or_invalid_principal(self) -> None:
        service = AIContextService()

        # Empty string
        with pytest.raises(ValueError, match="user_id cannot be blank or empty"):
            await service.assemble_ai_context("")

        # Whitespace only
        with pytest.raises(ValueError, match="user_id cannot be blank or empty"):
            await service.assemble_ai_context("   ")

        # Invalid type
        err_msg = "user_id must be a Principal instance or non-empty string"
        with pytest.raises(ValueError, match=err_msg):
            await service.assemble_ai_context(12345)  # type: ignore[arg-type]


class TestAIContextServiceReadOnlyInvariant:
    """Security tests verifying that AIContextService has zero write paths."""

    def test_no_write_or_mutation_methods_on_service(self) -> None:
        """Inspect all public and private methods on AIContextService."""
        service = AIContextService()
        disallowed_prefixes = (
            "create",
            "update",
            "delete",
            "save",
            "insert",
            "remove",
            "mutate",
            "set",
            "write",
            "modify",
            "drop",
            "alter",
        )

        all_methods = [m for m in dir(service) if callable(getattr(service, m))]
        for method_name in all_methods:
            for prefix in disallowed_prefixes:
                assert not method_name.startswith(prefix), (
                    f"Read-only violation: found method {method_name}"
                )

    @pytest.mark.asyncio
    async def test_zero_underlying_mutations_during_context_assembly(self) -> None:
        """Verify context assembly does not invoke write operations on dependencies."""
        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(return_value=[])
        portfolio_mock.create_portfolio = AsyncMock()
        portfolio_mock.update_portfolio = AsyncMock()
        portfolio_mock.delete_portfolio = AsyncMock()

        goal_mock = MagicMock()
        goal_mock.list_goals = MagicMock(return_value=[])
        goal_mock.create_goal = MagicMock()
        goal_mock.update_goal = MagicMock()
        goal_mock.delete_goal = MagicMock()

        risk_mock = _mock_risk_repository()
        risk_mock.create_assessment = MagicMock()

        user_mock = MagicMock()
        user_mock.get_profile = MagicMock(return_value=None)
        user_mock.update_profile = MagicMock()

        service = AIContextService(
            portfolio_service=portfolio_mock,
            goal_service=goal_mock,
            risk_repository=risk_mock,
            user_repository=user_mock,
        )

        context = await service.assemble_ai_context("usr_test_readonly")
        assert isinstance(context, UserAIContext)

        # Verify mutation methods were NEVER touched
        portfolio_mock.create_portfolio.assert_not_called()
        portfolio_mock.update_portfolio.assert_not_called()
        portfolio_mock.delete_portfolio.assert_not_called()

        goal_mock.create_goal.assert_not_called()
        goal_mock.update_goal.assert_not_called()
        goal_mock.delete_goal.assert_not_called()

        risk_mock.create_assessment.assert_not_called()
        user_mock.update_profile.assert_not_called()

    @pytest.mark.asyncio
    async def test_deterministic_idempotency_without_side_effects(self) -> None:
        """Multiple reads with identical underlying state produce identical outputs."""
        uid = "usr_idempotent_1"
        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(
            return_value=[_make_sample_portfolio("p1", uid, "Core", 1000.0, 800.0)]
        )
        portfolio_mock.list_holdings = AsyncMock(return_value=[])
        portfolio_mock.get_portfolio_summary = AsyncMock(
            return_value=_make_sample_portfolio_summary("p1", 1000.0, 800.0)
        )

        goal_mock = MagicMock()
        goal_mock.list_goals = MagicMock(return_value=[])

        risk_mock = _mock_risk_repository()

        user_mock = MagicMock()
        user_mock.get_profile = MagicMock(return_value=None)

        service = AIContextService(
            portfolio_service=portfolio_mock,
            goal_service=goal_mock,
            risk_repository=risk_mock,
            user_repository=user_mock,
        )

        ctx1 = await service.assemble_ai_context(uid)
        ctx2 = await service.assemble_ai_context(uid)

        assert ctx1.portfolio.total_portfolio_value == ctx2.portfolio.total_portfolio_value
        assert ctx1.portfolio.total_gain_loss == ctx2.portfolio.total_gain_loss
        assert ctx1.portfolio.status == ctx2.portfolio.status
        assert ctx1.goals.status == ctx2.goals.status
        assert ctx1.risk.status == ctx2.risk.status


class TestAIContextPortfolioAssembly:
    """Unit tests for assemble_portfolio_context."""

    @pytest.mark.asyncio
    async def test_single_portfolio_with_holdings_and_analytics(self) -> None:
        uid = "usr_single_port"
        pid = "port_growth_1"

        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(
            return_value=[_make_sample_portfolio(pid, uid, "Growth Fund", 12500.50, 10000.00)]
        )
        portfolio_mock.list_holdings = AsyncMock(return_value=_make_sample_holdings(pid))
        portfolio_mock.get_portfolio_summary = AsyncMock(
            return_value=_make_sample_portfolio_summary(pid, 12500.50, 10000.00)
        )

        service = AIContextService(portfolio_service=portfolio_mock)
        ctx = await service.assemble_portfolio_context(uid)

        assert ctx.has_portfolio is True
        assert ctx.portfolios_count == 1
        assert ctx.total_portfolio_value == 12500.50
        assert ctx.total_cost == 10000.00
        assert ctx.total_gain_loss == 2500.50
        assert ctx.total_gain_loss_pct == 25.0
        assert ctx.status == "AVAILABLE"

        port = ctx.portfolios[0]
        assert port.portfolio_id == pid
        assert port.name == "Growth Fund"
        assert port.holdings_count == 2
        assert len(port.top_holdings) == 2
        assert port.top_holdings[0].symbol == "AAPL"
        assert port.top_holdings[0].weight_pct == 72.0

        # Allocation checks
        assert len(port.asset_allocation) == 2
        assert port.asset_allocation[0].category == "EQUITY"
        assert port.asset_allocation[0].percentage == 72.00
        assert port.asset_allocation[1].category == "FIXED_INCOME"

        # Analytics checks (S3-PA01 integration)
        assert port.analytics.status in ("COMPLETE", "INSUFFICIENT_DATA")
        assert port.analytics.hhi is not None
        assert port.analytics.hhi > 0

    @pytest.mark.asyncio
    async def test_multi_portfolio_aggregation(self) -> None:
        uid = "usr_multi_port"
        p1 = _make_sample_portfolio("p1", uid, "Growth", 10000.00, 8000.00, 2000.00, 25.00, 1)
        p2 = _make_sample_portfolio("p2", uid, "Retirement", 20000.00, 15000.00, 5000.00, 33.33, 2)

        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(return_value=[p1, p2])
        portfolio_mock.list_holdings = AsyncMock(return_value=[])
        portfolio_mock.get_portfolio_summary = AsyncMock(
            side_effect=lambda pid, _: (
                _make_sample_portfolio_summary("p1", 10000.00, 8000.00)
                if pid == "p1"
                else _make_sample_portfolio_summary("p2", 20000.00, 15000.00)
            )
        )

        service = AIContextService(portfolio_service=portfolio_mock)
        ctx = await service.assemble_portfolio_context(uid)

        assert ctx.has_portfolio is True
        assert ctx.portfolios_count == 2
        assert ctx.total_portfolio_value == 30000.00
        assert ctx.total_cost == 23000.00
        assert ctx.total_gain_loss == 7000.00
        # 7000 / 23000 * 100 = 30.4347... -> 30.43
        assert ctx.total_gain_loss_pct == 30.43
        assert len(ctx.portfolios) == 2

    @pytest.mark.asyncio
    async def test_empty_portfolio_state(self) -> None:
        uid = "usr_no_port"
        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(return_value=[])

        service = AIContextService(portfolio_service=portfolio_mock)
        ctx = await service.assemble_portfolio_context(uid)

        assert ctx.has_portfolio is False
        assert ctx.portfolios_count == 0
        assert ctx.total_portfolio_value == 0.0
        assert ctx.total_cost == 0.0
        assert ctx.total_gain_loss == 0.0
        assert ctx.total_gain_loss_pct == 0.0
        assert ctx.portfolios == []
        assert ctx.status == "EMPTY"
        assert any("No portfolios found" in note for note in ctx.notes)

    @pytest.mark.asyncio
    async def test_portfolio_service_unavailable_error_handling(self) -> None:
        uid = "usr_err_port"
        portfolio_mock = MagicMock()
        err = RuntimeError("Database connection timed out")
        portfolio_mock.list_portfolios = AsyncMock(side_effect=err)

        service = AIContextService(portfolio_service=portfolio_mock)
        ctx = await service.assemble_portfolio_context(uid)

        assert ctx.has_portfolio is False
        assert ctx.portfolios_count == 0
        assert ctx.status == "UNAVAILABLE"
        assert any("Portfolio data is temporarily unavailable" in note for note in ctx.notes)
        assert "Database connection timed out" not in str(ctx.model_dump())

    @pytest.mark.asyncio
    async def test_portfolio_holdings_exception_fallback(self) -> None:
        """Gracefully handle portfolio_service.list_holdings exception with empty holdings."""
        uid = "usr_holdings_err"
        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(
            return_value=[_make_sample_portfolio("p_err_hld", uid, "Core", 5000.0, 4000.0)]
        )
        portfolio_mock.list_holdings = AsyncMock(side_effect=RuntimeError("Holdings fetch failed"))
        portfolio_mock.get_portfolio_summary = AsyncMock(
            return_value=_make_sample_portfolio_summary("p_err_hld", 5000.0, 4000.0)
        )

        service = AIContextService(portfolio_service=portfolio_mock)
        ctx = await service.assemble_portfolio_context(uid)

        assert ctx.has_portfolio is True
        assert ctx.portfolios_count == 1
        port = ctx.portfolios[0]
        assert port.holdings_count == 0
        assert port.top_holdings == []
        assert port.analytics.status == "INSUFFICIENT_DATA"
        assert any("Holdings are temporarily unavailable" in note for note in ctx.notes)
        assert "Holdings fetch failed" not in str(ctx.model_dump())

    @pytest.mark.asyncio
    async def test_portfolio_summary_exception_fallback(self) -> None:
        """Gracefully fallback to portfolio raw model when get_portfolio_summary fails."""
        uid = "usr_summary_err"
        portfolio_mock = MagicMock()
        sample_p = _make_sample_portfolio(
            "p_err_sum",
            uid,
            "Fallback Portfolio",
            total_value=7000.0,
            total_cost=6000.0,
            total_gain_loss=1000.0,
            total_gain_loss_pct=16.67,
        )
        portfolio_mock.list_portfolios = AsyncMock(return_value=[sample_p])
        portfolio_mock.list_holdings = AsyncMock(return_value=[])
        portfolio_mock.get_portfolio_summary = AsyncMock(
            side_effect=RuntimeError("Summary calculation failed")
        )

        service = AIContextService(portfolio_service=portfolio_mock)
        ctx = await service.assemble_portfolio_context(uid)

        assert ctx.has_portfolio is True
        assert ctx.portfolios_count == 1
        port = ctx.portfolios[0]
        assert port.total_value == 7000.0
        assert port.total_cost == 6000.0
        assert port.total_gain_loss == 1000.0
        assert port.total_gain_loss_pct == 16.67
        assert port.asset_allocation == []
        assert port.sector_allocation == []
        assert any("summary could not refresh" in note for note in ctx.notes)
        assert "Summary calculation failed" not in str(ctx.model_dump())

    @pytest.mark.asyncio
    async def test_portfolio_zero_cost_and_negative_gain(self) -> None:
        """Zero cost portfolio must avoid ZeroDivisionError and retain negative gain."""
        uid = "usr_zero_cost"
        portfolio_mock = MagicMock()
        sample_p = _make_sample_portfolio(
            "p_zero_cost",
            uid,
            "Gifted Stock",
            total_value=500.0,
            total_cost=0.0,
            total_gain_loss=500.0,
            total_gain_loss_pct=0.0,
        )
        portfolio_mock.list_portfolios = AsyncMock(return_value=[sample_p])
        portfolio_mock.list_holdings = AsyncMock(return_value=[])
        portfolio_mock.get_portfolio_summary = AsyncMock(
            return_value=_make_sample_portfolio_summary("p_zero_cost", 500.0, 0.0)
        )

        service = AIContextService(portfolio_service=portfolio_mock)
        ctx = await service.assemble_portfolio_context(uid)

        assert ctx.has_portfolio is True
        assert ctx.total_cost == 0.0
        assert ctx.total_gain_loss == 500.0
        assert ctx.total_gain_loss_pct == 0.0


class TestAIContextGoalAssembly:
    """Unit tests for assemble_goal_context."""

    def test_goals_with_contributions_and_annuity_parity(self) -> None:
        uid = "usr_goals_1"
        g1 = _make_sample_goal(
            "g1", "Down Payment", Decimal("50000.00"), Decimal("15000.00"), 3, is_on_track=True
        )
        g2 = _make_sample_goal(
            "g2", "Vacation", Decimal("5000.00"), Decimal("1000.00"), 1, is_on_track=False
        )

        goal_mock = MagicMock()
        goal_mock.list_goals = MagicMock(return_value=[g1, g2])
        goal_mock.list_contributions = MagicMock(return_value=[])

        def _calc_progress(goal: GoalResponse, _, as_of_date=None) -> GoalProgressResponse:
            if goal.goal_id == "g1":
                return _make_sample_goal_progress(
                    "g1", "Down Payment", Decimal("50000.00"), Decimal("15000.00"), is_on_track=True
                )
            return _make_sample_goal_progress(
                "g2", "Vacation", Decimal("5000.00"), Decimal("1000.00"), is_on_track=False
            )

        goal_mock.calculate_goal_progress = MagicMock(side_effect=_calc_progress)

        service = AIContextService(goal_service=goal_mock)
        ctx = service.assemble_goal_context(uid)

        assert ctx.has_goals is True
        assert ctx.goals_count == 2
        assert ctx.status == "AVAILABLE"
        assert ctx.on_track_goals_count == 1

        # Check total targets & currents
        assert ctx.total_target_amount == Decimal("55000.00")
        assert ctx.total_current_amount == Decimal("16000.00")

        # Check individual goals
        assert len(ctx.goals) == 2
        item1 = ctx.goals[0]
        assert item1.goal_id == "g1"
        assert item1.is_on_track is True
        assert item1.required_monthly_contribution == Decimal("850.25")
        assert item1.target_date == date(2028, 6, 1)

        # Check educational statement and formula summary preservation
        assert "constant monthly compounding" in ctx.assumptions_statement
        assert "Annuity-due" in ctx.formula_summary

    def test_empty_goals_state(self) -> None:
        uid = "usr_no_goals"
        goal_mock = MagicMock()
        goal_mock.list_goals = MagicMock(return_value=[])

        service = AIContextService(goal_service=goal_mock)
        ctx = service.assemble_goal_context(uid)

        assert ctx.has_goals is False
        assert ctx.goals_count == 0
        assert ctx.total_target_amount == Decimal("0.00")
        assert ctx.total_current_amount == Decimal("0.00")
        assert ctx.goals == []
        assert ctx.status == "EMPTY"
        assert any("No financial goals found" in note for note in ctx.notes)

    def test_goal_service_error_handling(self) -> None:
        uid = "usr_goal_err"
        goal_mock = MagicMock()
        goal_mock.list_goals = MagicMock(side_effect=Exception("Database lock error"))

        service = AIContextService(goal_service=goal_mock)
        ctx = service.assemble_goal_context(uid)

        assert ctx.has_goals is False
        assert ctx.status == "UNAVAILABLE"
        assert any("Goal data is temporarily unavailable" in note for note in ctx.notes)
        assert "Database lock error" not in str(ctx.model_dump())

    def test_goal_progress_failure_is_unavailable(self) -> None:
        goal_mock = MagicMock()
        goal_mock.list_goals = MagicMock(return_value=[_make_sample_goal()])
        goal_mock.list_contributions = MagicMock(side_effect=RuntimeError("private goal detail"))

        context = AIContextService(goal_service=goal_mock).assemble_goal_context("goal-owner")

        assert context.status == "UNAVAILABLE"
        assert context.goals == []
        assert "private goal detail" not in str(context.model_dump())

    def test_goal_completed_count_and_zero_target(self) -> None:
        """Goal marked is_completed increments completed_goals_count and zero target is handled."""
        uid = "usr_completed_goals"
        goal_1 = _make_sample_goal(
            "g_done",
            "Completed Goal",
            target_amount=Decimal("1000.00"),
            current_amount=Decimal("1200.00"),
        )
        prog_1 = _make_sample_goal_progress(
            "g_done",
            "Completed Goal",
            target_amount=Decimal("1000.00"),
            current_amount=Decimal("1200.00"),
        )
        prog_1.is_completed = True

        goal_2 = _make_sample_goal(
            "g_zero",
            "Zero Target Goal",
            target_amount=Decimal("0.00"),
            current_amount=Decimal("0.00"),
        )
        prog_2 = _make_sample_goal_progress(
            "g_zero",
            "Zero Target Goal",
            target_amount=Decimal("0.00"),
            current_amount=Decimal("0.00"),
        )
        prog_2.is_completed = False

        goal_mock = MagicMock()
        goal_mock.list_goals = MagicMock(return_value=[goal_1, goal_2])
        goal_mock.list_contributions = MagicMock(return_value=[])
        goal_mock.calculate_goal_progress = MagicMock(side_effect=[prog_1, prog_2])

        service = AIContextService(goal_service=goal_mock)
        ctx = service.assemble_goal_context(uid)

        assert ctx.has_goals is True
        assert ctx.goals_count == 2
        assert ctx.completed_goals_count == 1
        assert ctx.total_target_amount == Decimal("1000.00")
        assert ctx.total_current_amount == Decimal("1200.00")
        assert ctx.overall_progress_pct == Decimal("100.00")


class TestAIContextRiskAssembly:
    """Unit tests for assemble_risk_context."""

    def test_complete_risk_assessment_record(self) -> None:
        uid = "usr_risk_complete"
        risk_repo_mock = _mock_risk_repository(
            [
                {
                    "assessment_id": 1,
                    "user_id": uid,
                    "risk_profile": "BALANCED",
                    "score": 65.0,
                    "questionnaire_version": "v1",
                }
            ]
        )

        service = AIContextService(risk_repository=risk_repo_mock)
        ctx = service.assemble_risk_context(uid)

        assert ctx.has_assessment is True
        assert ctx.risk_category == "BALANCED"
        assert ctx.risk_score == 65.0
        assert ctx.questionnaire_version == "v1"
        assert ctx.status == "ASSESSED"

    def test_custom_risk_provider_injection(self) -> None:
        uid = "usr_custom_risk"
        service = AIContextService(
            risk_provider=lambda u: {
                "score": 88.5,
                "risk_profile": "GROWTH",
                "questionnaire_version": "v2",
                "dimension_scores": {"capacity": 85.0, "tolerance": 92.0},
            }
        )

        ctx = service.assemble_risk_context(uid)
        assert ctx.has_assessment is True
        assert ctx.risk_score == 88.5
        assert ctx.risk_category == "GROWTH"
        assert ctx.dimension_scores == {"capacity": 85.0, "tolerance": 92.0}
        assert ctx.status == "ASSESSED"

    def test_fallback_to_user_model_profile_when_no_assessment(self) -> None:
        uid = "123"
        user = UserModel(
            id=123,
            name="Alice",
            email="alice@test.com",
            hashed_password="pw",
            risk_profile="CONSERVATIVE",
        )

        risk_repo_mock = _mock_risk_repository()
        user_repo_mock = MagicMock()
        user_repo_mock.get_profile = MagicMock(return_value=user)

        service = AIContextService(
            risk_repository=risk_repo_mock,
            user_repository=user_repo_mock,
        )
        ctx = service.assemble_risk_context(uid)

        assert ctx.has_assessment is True
        assert ctx.risk_category == "CONSERVATIVE"
        assert ctx.risk_score is None
        assert ctx.status == "ASSESSED"
        assert any(
            "Static educational risk category" in note for note in ctx.assumptions_and_limitations
        )

    def test_unassessed_user_state(self) -> None:
        uid = "usr_risk_none"
        risk_repo_mock = _mock_risk_repository()
        user_repo_mock = MagicMock()
        user_repo_mock.get_profile = MagicMock(return_value=None)

        service = AIContextService(
            risk_repository=risk_repo_mock,
            user_repository=user_repo_mock,
        )
        ctx = service.assemble_risk_context(uid)

        assert ctx.has_assessment is False
        assert ctx.risk_category is None
        assert ctx.risk_score is None
        assert ctx.status == "NOT_ASSESSED"
        assert any("User has not completed" in note for note in ctx.assumptions_and_limitations)

    def test_risk_custom_provider_exception(self) -> None:
        """Custom risk provider exception returns UNAVAILABLE status gracefully."""
        uid = "usr_risk_prov_err"

        def broken_provider(user_id: str) -> None:
            raise RuntimeError("Risk ML endpoint timeout")

        service = AIContextService(risk_provider=broken_provider)
        ctx = service.assemble_risk_context(uid)

        assert ctx.has_assessment is False
        assert ctx.status == "UNAVAILABLE"
        assert any(
            "Risk assessment is temporarily unavailable" in note
            for note in ctx.assumptions_and_limitations
        )
        assert "Risk ML endpoint timeout" not in str(ctx.model_dump())

    def test_risk_repository_failure_preserves_user_profile_fallback(self) -> None:
        user = UserModel(
            id=12345,
            name="Risk Fallback",
            email="risk-fallback@example.com",
            hashed_password="hashed",
            risk_profile="CONSERVATIVE",
        )
        risk_repo_mock = MagicMock()
        risk_repo_mock.get_latest_assessment = MagicMock(
            side_effect=RuntimeError("assessment store unavailable")
        )
        user_repo_mock = MagicMock()
        user_repo_mock.get_profile = MagicMock(return_value=user)

        context = AIContextService(
            risk_repository=risk_repo_mock,
            user_repository=user_repo_mock,
        ).assemble_risk_context("12345")

        assert context.status == "ASSESSED"
        assert context.risk_category == "CONSERVATIVE"
        assert context.risk_score is None
        assert any(
            "questionnaire assessment could not be loaded" in note
            for note in context.assumptions_and_limitations
        )
        assert "assessment store unavailable" not in str(context.model_dump())

    def test_risk_repository_exception_is_unavailable_without_profile(self) -> None:
        """A repository failure must not be reported as a verified unassessed state."""
        uid = "usr_risk_repo_err"
        risk_repo_mock = MagicMock()
        risk_repo_mock.get_latest_assessment = MagicMock(side_effect=RuntimeError("DB error"))
        user_repo_mock = MagicMock()
        user_repo_mock.get_profile = MagicMock(return_value=None)

        service = AIContextService(risk_repository=risk_repo_mock, user_repository=user_repo_mock)
        ctx = service.assemble_risk_context(uid)

        assert ctx.has_assessment is False
        assert ctx.status == "UNAVAILABLE"
        assert "DB error" not in str(ctx.model_dump())

    def test_risk_user_repository_exception_is_unavailable(self) -> None:
        """A user-profile lookup failure must not be reported as NOT_ASSESSED."""
        uid = "12345"
        risk_repo_mock = _mock_risk_repository()
        user_repo_mock = MagicMock()
        user_repo_mock.get_profile = MagicMock(side_effect=RuntimeError("User DB query crashed"))

        service = AIContextService(risk_repository=risk_repo_mock, user_repository=user_repo_mock)
        ctx = service.assemble_risk_context(uid)

        assert ctx.has_assessment is False
        assert ctx.status == "UNAVAILABLE"
        assert "User DB query crashed" not in str(ctx.model_dump())

    def test_missing_assessment_score_does_not_invent_zero(self) -> None:
        risk_repo_mock = MagicMock()
        risk_repo_mock.get_latest_assessment = MagicMock(
            return_value={
                "assessment_id": 1,
                "user_id": "123",
                "risk_profile": "Moderate",
                "questionnaire_version": "v1",
            }
        )
        user_repo_mock = MagicMock()
        user_repo_mock.get_profile = MagicMock(return_value=None)

        service = AIContextService(
            risk_repository=risk_repo_mock,
            user_repository=user_repo_mock,
        )
        context = service.assemble_risk_context("123")

        assert context.status == "ASSESSED"
        assert context.has_assessment is True
        assert context.risk_score is None
        assert context.risk_category == "Moderate"

    def test_assessment_without_score_or_category_is_unavailable(self) -> None:
        risk_repo_mock = MagicMock()
        risk_repo_mock.get_latest_assessment = MagicMock(
            return_value={"assessment_id": 1, "user_id": "123"}
        )

        context = AIContextService(
            risk_repository=risk_repo_mock,
            user_repository=MagicMock(get_profile=MagicMock(return_value=None)),
        ).assemble_risk_context("123")

        assert context.status == "UNAVAILABLE"
        assert context.has_assessment is False
        assert context.risk_score is None

    @pytest.mark.parametrize(
        "provider_result",
        [
            {"score": float("nan"), "risk_profile": "Moderate"},
            {"score": 101.0, "risk_profile": "Aggressive"},
            {
                "score": 42.0,
                "risk_profile": "Moderate",
                "dimension_scores": {"capacity": float("inf")},
            },
            ["not", "an", "object"],
        ],
    )
    def test_malformed_custom_risk_provider_result_is_unavailable(
        self, provider_result: Any
    ) -> None:
        service = AIContextService(risk_provider=lambda _: provider_result)

        context = service.assemble_risk_context("provider-user")

        assert context.status == "UNAVAILABLE"
        assert context.has_assessment is False
        assert context.risk_score is None

    def test_risk_repository_exposes_latest_assessment_per_user(self) -> None:
        repository = RiskRepository()
        repository.create_assessment(1, "v1", 25.0, "Conservative", [])
        repository.create_assessment(2, "v1", 70.0, "Aggressive", [])
        repository.create_assessment(1, "v1", 55.0, "Moderate", [])

        latest = repository.get_latest_assessment("1")

        assert latest is not None
        assert latest["assessment_id"] == 3
        assert latest["score"] == 55.0
        other_owner_assessment = repository.get_latest_assessment("2")
        assert other_owner_assessment is not None
        assert other_owner_assessment["score"] == 70.0
        assert repository.get_latest_assessment("3") is None


class TestAIContextOverallAssembly:
    """Unit tests for assemble_ai_context overall flow and contracts."""

    @pytest.mark.asyncio
    async def test_complete_context_status(self) -> None:
        uid = "usr_all_complete"
        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(
            return_value=[_make_sample_portfolio("p1", uid, "Fund", 1000.0, 800.0)]
        )
        portfolio_mock.list_holdings = AsyncMock(return_value=[])
        portfolio_mock.get_portfolio_summary = AsyncMock(
            return_value=_make_sample_portfolio_summary("p1", 1000.0, 800.0)
        )

        goal_mock = MagicMock()
        goal_mock.list_goals = MagicMock(return_value=[_make_sample_goal("g1", "Goal")])
        goal_mock.list_contributions = MagicMock(return_value=[])
        goal_mock.calculate_goal_progress = MagicMock(
            return_value=_make_sample_goal_progress("g1", "Goal")
        )

        risk_repo_mock = _mock_risk_repository(
            [
                {
                    "assessment_id": 1,
                    "user_id": uid,
                    "risk_profile": "BALANCED",
                    "score": 50.0,
                }
            ]
        )

        service = AIContextService(
            portfolio_service=portfolio_mock,
            goal_service=goal_mock,
            risk_repository=risk_repo_mock,
        )

        ctx = await service.assemble_ai_context(uid)

        assert ctx.overall_status == "COMPLETE"
        assert ctx.portfolio.has_portfolio is True
        assert ctx.goals.has_goals is True
        assert ctx.risk.has_assessment is True
        assert ctx.educational_boundary == EDUCATIONAL_BOUNDARY_DISCLAIMER
        assert ctx.as_of.tzinfo is not None

    @pytest.mark.asyncio
    async def test_empty_context_status(self) -> None:
        uid = "usr_all_empty"
        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(return_value=[])

        goal_mock = MagicMock()
        goal_mock.list_goals = MagicMock(return_value=[])

        risk_repo_mock = _mock_risk_repository()
        user_mock = MagicMock()
        user_mock.get_profile = MagicMock(return_value=None)

        service = AIContextService(
            portfolio_service=portfolio_mock,
            goal_service=goal_mock,
            risk_repository=risk_repo_mock,
            user_repository=user_mock,
        )

        ctx = await service.assemble_ai_context(uid)

        assert ctx.overall_status == "EMPTY"
        assert ctx.portfolio.has_portfolio is False
        assert ctx.goals.has_goals is False
        assert ctx.risk.has_assessment is False

    @pytest.mark.asyncio
    async def test_partial_context_status(self) -> None:
        uid = "usr_partial"
        # User has goals, but no portfolio and no risk assessment
        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(return_value=[])

        goal_mock = MagicMock()
        goal_mock.list_goals = MagicMock(return_value=[_make_sample_goal("g1", "Goal")])
        goal_mock.list_contributions = MagicMock(return_value=[])
        goal_mock.calculate_goal_progress = MagicMock(
            return_value=_make_sample_goal_progress("g1", "Goal")
        )

        risk_repo_mock = _mock_risk_repository()
        user_mock = MagicMock()
        user_mock.get_profile = MagicMock(return_value=None)

        service = AIContextService(
            portfolio_service=portfolio_mock,
            goal_service=goal_mock,
            risk_repository=risk_repo_mock,
            user_repository=user_mock,
        )

        ctx = await service.assemble_ai_context(uid)

        assert ctx.overall_status == "PARTIAL"
        assert ctx.portfolio.has_portfolio is False
        assert ctx.goals.has_goals is True
        assert ctx.risk.has_assessment is False

    @pytest.mark.asyncio
    async def test_unavailable_sections_are_not_reported_as_empty(self) -> None:
        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(
            side_effect=RuntimeError("postgres://private-connection-detail")
        )
        goal_mock = MagicMock()
        goal_mock.list_goals = MagicMock(side_effect=RuntimeError("private goal detail"))

        def broken_risk_provider(_: str) -> None:
            raise RuntimeError("private provider detail")

        service = AIContextService(
            portfolio_service=portfolio_mock,
            goal_service=goal_mock,
            risk_repository=_mock_risk_repository(),
            user_repository=MagicMock(get_profile=MagicMock(return_value=None)),
            risk_provider=broken_risk_provider,
        )

        context = await service.assemble_ai_context("123")

        assert context.overall_status == "PARTIAL"
        assert context.portfolio.status == "UNAVAILABLE"
        assert context.goals.status == "UNAVAILABLE"
        assert context.risk.status == "UNAVAILABLE"
        serialized = context.model_dump_json()
        assert "private-connection-detail" not in serialized
        assert "private goal detail" not in serialized
        assert "private provider detail" not in serialized

    @pytest.mark.asyncio
    async def test_invalid_root_as_of_date_is_rejected_before_assembly(self) -> None:
        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(return_value=[])
        goal_mock = MagicMock()
        goal_mock.list_goals = MagicMock(return_value=[])

        service = AIContextService(
            portfolio_service=portfolio_mock,
            goal_service=goal_mock,
            risk_repository=_mock_risk_repository(),
            user_repository=MagicMock(get_profile=MagicMock(return_value=None)),
        )

        with pytest.raises(ValueError, match="ISO calendar date"):
            await service.assemble_ai_context("123", as_of_date="2024-02-31")

        portfolio_mock.list_portfolios.assert_not_awaited()
        goal_mock.list_goals.assert_not_called()

    def test_factory_and_singleton(self) -> None:
        factory_service = get_ai_context_service()
        assert isinstance(factory_service, AIContextService)

    @pytest.mark.asyncio
    async def test_ai_context_concurrent_safe(self) -> None:
        """Concurrent calls to assemble_ai_context across multiple users execute in isolation."""
        service = AIContextService(
            portfolio_service=MagicMock(list_portfolios=AsyncMock(return_value=[])),
            goal_service=MagicMock(list_goals=MagicMock(return_value=[])),
            risk_repository=_mock_risk_repository(),
            user_repository=MagicMock(get_profile=MagicMock(return_value=None)),
        )

        user_ids = [f"usr_concurrent_{i}" for i in range(10)]
        results = await asyncio.gather(*(service.assemble_ai_context(uid) for uid in user_ids))

        assert len(results) == 10
        for i, ctx in enumerate(results):
            assert ctx.user_id == user_ids[i]
            assert ctx.overall_status == "EMPTY"

    @pytest.mark.asyncio
    async def test_root_assembles_sync_context_sections_concurrently(self) -> None:
        section_barrier = threading.Barrier(2)

        def list_goals(_: str) -> list[GoalResponse]:
            section_barrier.wait(timeout=2)
            return []

        def risk_provider(_: str) -> None:
            section_barrier.wait(timeout=2)
            return None

        service = AIContextService(
            portfolio_service=MagicMock(list_portfolios=AsyncMock(return_value=[])),
            goal_service=MagicMock(list_goals=MagicMock(side_effect=list_goals)),
            risk_repository=_mock_risk_repository(),
            user_repository=MagicMock(get_profile=MagicMock(return_value=None)),
            risk_provider=risk_provider,
        )

        context = await asyncio.wait_for(service.assemble_ai_context("parallel-user"), timeout=3)

        assert context.goals.status == "EMPTY"
        assert context.risk.status == "NOT_ASSESSED"
        assert context.overall_status == "EMPTY"

    def test_default_helpers(self) -> None:
        """_default_returns and _default_var helper functions return expected schema structures."""
        ret = _default_returns()
        assert "cumulative" in ret
        assert "annualized" in ret
        assert "daily_mean" in ret
        assert ret["cumulative"] is None

        var = _default_var()
        assert "historical" in var
        assert "parametric" in var
        assert var["confidence_level"] == 0.95
        assert var["horizon_days"] == 1

    def test_strict_read_only_invariant_reflection(self) -> None:
        """Reflection audit: AIContextService must NOT expose any mutating or write methods."""
        forbidden_substrings = [
            "create",
            "insert",
            "update",
            "delete",
            "remove",
            "save",
            "commit",
            "rollback",
            "write",
            "mutate",
        ]
        methods = [
            m
            for m in dir(AIContextService)
            if not m.startswith("_") and callable(getattr(AIContextService, m))
        ]
        for m in methods:
            for forbidden in forbidden_substrings:
                assert forbidden not in m.lower(), (
                    f"Method '{m}' violates strict read-only invariant!"
                )


# ===========================================================================
# S5-LI01 Nilisha Review Findings Regression Test Suites
# ===========================================================================


class TestAIContextPartialPortfolioFailureRegression:
    """
    Finding 1 Regression:
    Ensures portfolio holdings failure is distinguishable from empty holdings,
    portfolio status accurately reflects partial/unavailable failures, and root
    context status never becomes COMPLETE when holdings retrieval fails.
    """

    @pytest.mark.asyncio
    async def test_successful_empty_holdings_is_available_not_partial(self) -> None:
        """A portfolio with 0 holdings retrieved is AVAILABLE, allowing COMPLETE root."""
        uid = "usr_empty_holdings"
        pid = "port_empty_hld"
        p = _make_sample_portfolio(pid, uid, "Empty Holdings Fund", 0.0, 0.0, 0.0, 0.0, 0)

        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(return_value=[p])
        # Successful lookup returns empty list (no exception)
        portfolio_mock.list_holdings = AsyncMock(return_value=[])
        portfolio_mock.get_portfolio_summary = AsyncMock(
            return_value=_make_sample_portfolio_summary(pid, 0.0, 0.0)
        )

        goal_mock = MagicMock()
        goal_mock.list_goals = MagicMock(return_value=[_make_sample_goal("g1", "Goal")])
        goal_mock.list_contributions = MagicMock(return_value=[])
        goal_mock.calculate_goal_progress = MagicMock(
            return_value=_make_sample_goal_progress("g1", "Goal")
        )

        risk_repo_mock = _mock_risk_repository(
            [
                {
                    "assessment_id": 1,
                    "user_id": uid,
                    "risk_profile": "BALANCED",
                    "score": 50.0,
                }
            ]
        )

        service = AIContextService(
            portfolio_service=portfolio_mock,
            goal_service=goal_mock,
            risk_repository=risk_repo_mock,
            user_repository=MagicMock(get_profile=MagicMock(return_value=None)),
        )

        ctx = await service.assemble_ai_context(uid)

        # Portfolio status must be AVAILABLE (not PARTIAL, not UNAVAILABLE)
        assert ctx.portfolio.status == "AVAILABLE"
        assert ctx.portfolio.has_portfolio is True
        assert ctx.portfolio.portfolios_count == 1
        assert ctx.portfolio.portfolios[0].holdings_count == 0

        # Root context is COMPLETE because goals and risk are available
        assert ctx.overall_status == "COMPLETE"

    @pytest.mark.asyncio
    async def test_holdings_lookup_failure_reports_partial_portfolio_and_root_status(self) -> None:
        """When list_holdings fails with an exception, portfolio status is PARTIAL."""
        uid = "usr_holdings_fail"
        pid = "port_hld_fail"
        p = _make_sample_portfolio(pid, uid, "Active Fund", 5000.0, 4000.0)

        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(return_value=[p])
        # Holdings retrieval fails with an exception!
        portfolio_mock.list_holdings = AsyncMock(
            side_effect=RuntimeError("Transient Postgres connection reset")
        )
        portfolio_mock.get_portfolio_summary = AsyncMock(
            return_value=_make_sample_portfolio_summary(pid, 5000.0, 4000.0)
        )

        goal_mock = MagicMock()
        goal_mock.list_goals = MagicMock(return_value=[_make_sample_goal("g1", "Goal")])
        goal_mock.list_contributions = MagicMock(return_value=[])
        goal_mock.calculate_goal_progress = MagicMock(
            return_value=_make_sample_goal_progress("g1", "Goal")
        )

        risk_repo_mock = _mock_risk_repository(
            [
                {
                    "assessment_id": 1,
                    "user_id": uid,
                    "risk_profile": "BALANCED",
                    "score": 50.0,
                }
            ]
        )

        service = AIContextService(
            portfolio_service=portfolio_mock,
            goal_service=goal_mock,
            risk_repository=risk_repo_mock,
            user_repository=MagicMock(get_profile=MagicMock(return_value=None)),
        )

        ctx = await service.assemble_ai_context(uid)

        # Portfolio status must NOT be AVAILABLE
        assert ctx.portfolio.status == "PARTIAL"
        assert ctx.portfolio.data_status == "UNAVAILABLE"
        assert ctx.portfolio.portfolios[0].data_status == "UNAVAILABLE"
        assert any("Holdings are temporarily unavailable" in note for note in ctx.portfolio.notes)

        # Root context status must NOT be COMPLETE even though goals and risk are present!
        assert ctx.overall_status == "PARTIAL"
        assert ctx.overall_status != "COMPLETE"

    @pytest.mark.asyncio
    async def test_multi_portfolio_partial_holdings_failure(self) -> None:
        """Multi-portfolio: one succeeds, one fails -> overall portfolio is PARTIAL."""
        uid = "usr_multi_partial"
        p1 = _make_sample_portfolio("p1", uid, "Good Fund", 10000.0, 8000.0)
        p2 = _make_sample_portfolio("p2", uid, "Failing Fund", 5000.0, 4000.0)

        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(return_value=[p1, p2])
        portfolio_mock.list_holdings = AsyncMock(
            side_effect=lambda pid, _: (
                _make_sample_holdings(pid)
                if pid == "p1"
                else (_ for _ in ()).throw(RuntimeError("p2 holdings fail"))
            )
        )
        portfolio_mock.get_portfolio_summary = AsyncMock(
            side_effect=lambda pid, _: (
                _make_sample_portfolio_summary("p1", 10000.0, 8000.0)
                if pid == "p1"
                else _make_sample_portfolio_summary("p2", 5000.0, 4000.0)
            )
        )

        service = AIContextService(portfolio_service=portfolio_mock)
        summary_ctx = await service.assemble_portfolio_context(uid)

        assert summary_ctx.status == "PARTIAL"
        assert summary_ctx.portfolios_count == 2
        assert summary_ctx.portfolios[0].holdings_count == 2
        assert summary_ctx.portfolios[1].holdings_count == 0
        assert summary_ctx.portfolios[1].data_status == "UNAVAILABLE"
        assert summary_ctx.data_status == "UNAVAILABLE"

    @pytest.mark.asyncio
    async def test_failure_isolation_between_distinct_users(self) -> None:
        """Holdings failure for User A does not contaminate User B's portfolio context."""
        uid_a = "usr_failing_tenant"
        uid_b = "usr_healthy_tenant"

        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(
            side_effect=lambda uid: (
                [_make_sample_portfolio("p_a", uid_a, "A Fund", 5000.0, 4000.0)]
                if uid == uid_a
                else [_make_sample_portfolio("p_b", uid_b, "B Fund", 8000.0, 6000.0)]
            )
        )
        portfolio_mock.list_holdings = AsyncMock(
            side_effect=lambda pid, uid: (
                (_ for _ in ()).throw(RuntimeError("DB error for user A"))
                if uid == uid_a
                else _make_sample_holdings(pid, uid)
            )
        )

        def _get_summary(pid: str, uid: str) -> Any:
            if uid == uid_a:
                return _make_sample_portfolio_summary("p_a", 5000.0, 4000.0)
            summary_b = MagicMock()
            summary_b.portfolio_id = "p_b"
            summary_b.total_value = 8000.0
            summary_b.total_cost = 6000.0
            summary_b.total_gain_loss = 2000.0
            summary_b.total_gain_loss_pct = 33.33
            summary_b.quote_source = "MockMarketFeed"
            summary_b.quote_timestamp = datetime(2026, 11, 30, 9, 30, tzinfo=timezone.utc)
            summary_b.data_status = "LIVE"
            summary_b.asset_allocation = []
            summary_b.sector_allocation = []
            return summary_b

        portfolio_mock.get_portfolio_summary = AsyncMock(side_effect=_get_summary)

        service = AIContextService(portfolio_service=portfolio_mock)

        ctx_a = await service.assemble_portfolio_context(uid_a)
        ctx_b = await service.assemble_portfolio_context(uid_b)

        assert ctx_a.status == "PARTIAL"
        assert ctx_b.status == "AVAILABLE"
        assert ctx_b.portfolios[0].holdings_count == 2
        assert ctx_b.portfolios[0].data_status == "LIVE"


class TestAIContextMarketFreshnessMetadataRegression:
    """
    Finding 2 Regression:
    Ensures quote source, quote timestamp, and portfolio data status propagate
    truthfully, context assembly time remains distinct from quote time, stale/yfinance
    quotes are never mislabeled as LIVE, and unverifiable valuation is marked UNAVAILABLE.
    """

    @pytest.mark.asyncio
    async def test_quote_source_timestamp_and_status_propagation(self) -> None:
        """Authoritative quote source, quote timestamp, and status propagate to AI context."""
        uid = "usr_freshness_prop"
        pid = "port_freshness"
        p = _make_sample_portfolio(pid, uid, "Verified Fund", 12500.50, 10000.00)

        quote_time = datetime(2026, 11, 30, 9, 30, 0, tzinfo=timezone.utc)
        h1 = MagicMock()
        h1.symbol = "AAPL"
        h1.name = "Apple Inc."
        h1.quantity = 50.0
        h1.current_value = 9000.00
        h1.asset_class = AssetClass.EQUITY
        h1.sector = "Technology"
        h1.quote_source = "MockMarketDataProvider"
        h1.quote_timestamp = quote_time
        h1.is_stale = False

        summary_resp = MagicMock()
        summary_resp.portfolio_id = pid
        summary_resp.total_value = 12500.50
        summary_resp.total_cost = 10000.00
        summary_resp.total_gain_loss = 2500.50
        summary_resp.total_gain_loss_pct = 25.00
        summary_resp.quote_source = "MockMarketDataProvider"
        summary_resp.quote_timestamp = quote_time
        summary_resp.data_status = "LIVE"
        summary_resp.asset_allocation = [
            AllocationItem(category="EQUITY", value=9000.00, percentage=72.00)
        ]
        summary_resp.sector_allocation = [
            AllocationItem(category="Technology", value=9000.00, percentage=72.00)
        ]

        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(return_value=[p])
        portfolio_mock.list_holdings = AsyncMock(return_value=[h1])
        portfolio_mock.get_portfolio_summary = AsyncMock(return_value=summary_resp)

        service = AIContextService(
            portfolio_service=portfolio_mock,
            goal_service=MagicMock(list_goals=MagicMock(return_value=[])),
            risk_repository=_mock_risk_repository(),
            user_repository=MagicMock(get_profile=MagicMock(return_value=None)),
        )

        ctx = await service.assemble_ai_context(uid)

        # 1. Propagation to portfolio summary context
        assert ctx.portfolio.quote_source == "MockMarketDataProvider"
        assert ctx.portfolio.quote_timestamp == quote_time
        assert ctx.portfolio.data_status == "LIVE"

        # 2. Propagation to individual portfolio item and holding
        port_item = ctx.portfolio.portfolios[0]
        assert port_item.quote_source == "MockMarketDataProvider"
        assert port_item.quote_timestamp == quote_time
        assert port_item.data_status == "LIVE"
        assert port_item.top_holdings[0].quote_source == "MockMarketDataProvider"
        assert port_item.top_holdings[0].quote_timestamp == quote_time

        # 3. Propagation to unified root context
        assert ctx.quote_source == "MockMarketDataProvider"
        assert ctx.quote_timestamp == quote_time
        assert ctx.data_status == "LIVE"

        # 4. Context assembly timestamp (as_of) is distinct from quote timestamp
        assert ctx.as_of != quote_time
        assert ctx.as_of.tzinfo is not None

    @pytest.mark.asyncio
    async def test_missing_quote_metadata_handled_safely_without_fabrication(self) -> None:
        """Missing quote source and timestamp are preserved as None, never fabricated."""
        uid = "usr_no_quote_meta"
        pid = "port_no_meta"
        p = _make_sample_portfolio(pid, uid, "No Meta Fund", 5000.0, 4000.0)

        holdings = _make_sample_holdings(pid, uid)
        summary_resp = _make_sample_portfolio_summary(pid, 5000.0, 4000.0)

        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(return_value=[p])
        portfolio_mock.list_holdings = AsyncMock(return_value=holdings)
        portfolio_mock.get_portfolio_summary = AsyncMock(return_value=summary_resp)

        service = AIContextService(portfolio_service=portfolio_mock)
        ctx = await service.assemble_ai_context(uid)

        assert ctx.portfolio.quote_source is None
        assert ctx.portfolio.quote_timestamp is None
        assert ctx.quote_source is None
        assert ctx.quote_timestamp is None
        # Missing quote metadata must never produce LIVE data status
        assert ctx.portfolio.data_status != "LIVE"
        assert ctx.portfolio.data_status == "UNAVAILABLE"
        assert ctx.data_status != "LIVE"
        assert ctx.data_status == "UNAVAILABLE"
        assert ctx.portfolio.portfolios[0].data_status != "LIVE"
        assert ctx.portfolio.portfolios[0].data_status == "UNAVAILABLE"

    @pytest.mark.asyncio
    async def test_missing_quote_source_never_reports_live(self) -> None:
        """
        When authoritative timestamp exists but quote source is missing,
        valuation is UNAVAILABLE (never LIVE).
        """
        uid = "usr_missing_source"
        pid = "port_missing_source"
        p = _make_sample_portfolio(pid, uid, "No Source Fund", 5000.0, 4000.0)

        quote_time = datetime(2026, 11, 30, 9, 30, 0, tzinfo=timezone.utc)
        h = MagicMock()
        h.symbol = "AAPL"
        h.name = "Apple Inc."
        h.quantity = 10.0
        h.current_value = 1800.0
        h.asset_class = AssetClass.EQUITY
        h.sector = "Technology"
        h.quote_source = None  # Missing quote source!
        h.quote_timestamp = quote_time
        h.is_stale = False

        summary_mock = MagicMock()
        summary_mock.portfolio_id = pid
        summary_mock.total_value = 5000.0
        summary_mock.total_cost = 4000.0
        summary_mock.total_gain_loss = 1000.0
        summary_mock.total_gain_loss_pct = 25.0
        summary_mock.quote_source = None  # Missing quote source!
        summary_mock.quote_timestamp = quote_time
        summary_mock.data_status = "LIVE"  # Attempting to claim LIVE
        summary_mock.asset_allocation = []
        summary_mock.sector_allocation = []

        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(return_value=[p])
        portfolio_mock.list_holdings = AsyncMock(return_value=[h])
        portfolio_mock.get_portfolio_summary = AsyncMock(return_value=summary_mock)

        service = AIContextService(portfolio_service=portfolio_mock)
        ctx = await service.assemble_ai_context(uid)

        # Quote source is missing, so valuation cannot be verified as LIVE
        assert ctx.portfolio.quote_source is None
        assert ctx.quote_source is None
        assert ctx.portfolio.quote_timestamp == quote_time
        assert ctx.portfolio.data_status != "LIVE"
        assert ctx.portfolio.data_status == "UNAVAILABLE"
        assert ctx.data_status != "LIVE"
        assert ctx.data_status == "UNAVAILABLE"
        assert ctx.portfolio.portfolios[0].data_status != "LIVE"
        assert ctx.portfolio.portfolios[0].data_status == "UNAVAILABLE"
        assert ctx.portfolio.portfolios[0].top_holdings[0].data_status != "LIVE"
        assert ctx.portfolio.portfolios[0].top_holdings[0].data_status == "UNAVAILABLE"

    @pytest.mark.asyncio
    async def test_missing_authoritative_timestamp_never_reports_live(self) -> None:
        """
        When quote source exists but authoritative timestamp is missing,
        valuation is UNAVAILABLE (never LIVE).
        """
        uid = "usr_missing_ts"
        pid = "port_missing_ts"
        p = _make_sample_portfolio(pid, uid, "No Timestamp Fund", 5000.0, 4000.0)

        h = MagicMock()
        h.symbol = "MSFT"
        h.name = "Microsoft Corp."
        h.quantity = 10.0
        h.current_value = 2000.0
        h.asset_class = AssetClass.EQUITY
        h.sector = "Technology"
        h.quote_source = "AuthoritativeFeed"
        h.quote_timestamp = None  # Missing timestamp!
        h.is_stale = False

        summary_mock = MagicMock()
        summary_mock.portfolio_id = pid
        summary_mock.total_value = 5000.0
        summary_mock.total_cost = 4000.0
        summary_mock.total_gain_loss = 1000.0
        summary_mock.total_gain_loss_pct = 25.0
        summary_mock.quote_source = "AuthoritativeFeed"
        summary_mock.quote_timestamp = None  # Missing timestamp!
        summary_mock.data_status = "LIVE"  # Attempting to claim LIVE
        summary_mock.asset_allocation = []
        summary_mock.sector_allocation = []

        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(return_value=[p])
        portfolio_mock.list_holdings = AsyncMock(return_value=[h])
        portfolio_mock.get_portfolio_summary = AsyncMock(return_value=summary_mock)

        service = AIContextService(portfolio_service=portfolio_mock)
        ctx = await service.assemble_ai_context(uid)

        # Quote timestamp is missing, so valuation freshness cannot be verified as LIVE
        assert ctx.portfolio.quote_source == "AuthoritativeFeed"
        assert ctx.portfolio.quote_timestamp is None
        assert ctx.quote_timestamp is None
        assert ctx.portfolio.data_status != "LIVE"
        assert ctx.portfolio.data_status == "UNAVAILABLE"
        assert ctx.data_status != "LIVE"
        assert ctx.data_status == "UNAVAILABLE"
        assert ctx.portfolio.portfolios[0].data_status != "LIVE"
        assert ctx.portfolio.portfolios[0].data_status == "UNAVAILABLE"
        assert ctx.portfolio.portfolios[0].top_holdings[0].data_status != "LIVE"
        assert ctx.portfolio.portfolios[0].top_holdings[0].data_status == "UNAVAILABLE"

    @pytest.mark.asyncio
    async def test_both_metadata_missing_never_reports_live(self) -> None:
        """
        When both quote source and timestamp are missing,
        valuation is UNAVAILABLE (never LIVE).
        """
        uid = "usr_both_missing"
        pid = "port_both_missing"
        p = _make_sample_portfolio(pid, uid, "Both Missing Fund", 5000.0, 4000.0)

        h = MagicMock()
        h.symbol = "GOOGL"
        h.name = "Alphabet Inc."
        h.quantity = 10.0
        h.current_value = 1500.0
        h.asset_class = AssetClass.EQUITY
        h.sector = "Technology"
        h.quote_source = None
        h.quote_timestamp = None
        h.is_stale = False

        summary_mock = MagicMock()
        summary_mock.portfolio_id = pid
        summary_mock.total_value = 5000.0
        summary_mock.total_cost = 4000.0
        summary_mock.total_gain_loss = 1000.0
        summary_mock.total_gain_loss_pct = 25.0
        summary_mock.quote_source = None
        summary_mock.quote_timestamp = None
        summary_mock.data_status = "LIVE"
        summary_mock.asset_allocation = []
        summary_mock.sector_allocation = []

        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(return_value=[p])
        portfolio_mock.list_holdings = AsyncMock(return_value=[h])
        portfolio_mock.get_portfolio_summary = AsyncMock(return_value=summary_mock)

        service = AIContextService(portfolio_service=portfolio_mock)
        ctx = await service.assemble_ai_context(uid)

        assert ctx.portfolio.quote_source is None
        assert ctx.portfolio.quote_timestamp is None
        assert ctx.quote_source is None
        assert ctx.quote_timestamp is None
        assert ctx.portfolio.data_status != "LIVE"
        assert ctx.portfolio.data_status == "UNAVAILABLE"
        assert ctx.data_status != "LIVE"
        assert ctx.data_status == "UNAVAILABLE"
        assert ctx.portfolio.portfolios[0].data_status != "LIVE"
        assert ctx.portfolio.portfolios[0].data_status == "UNAVAILABLE"
        assert ctx.portfolio.portfolios[0].top_holdings[0].data_status != "LIVE"
        assert ctx.portfolio.portfolios[0].top_holdings[0].data_status == "UNAVAILABLE"

    @pytest.mark.asyncio
    async def test_stale_quote_downgrades_live_to_delayed(self) -> None:
        """If any holding is flagged as stale, data_status cannot remain LIVE; it is DELAYED."""
        uid = "usr_stale_downgrade"
        pid = "port_stale"
        p = _make_sample_portfolio(pid, uid, "Stale Fund", 5000.0, 4000.0)

        holdings = _make_sample_holdings(pid, uid)
        holdings[0].is_stale = True  # Stale holding!

        summary_resp = _make_sample_portfolio_summary(pid, 5000.0, 4000.0)

        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(return_value=[p])
        portfolio_mock.list_holdings = AsyncMock(return_value=holdings)
        portfolio_mock.get_portfolio_summary = AsyncMock(return_value=summary_resp)

        service = AIContextService(portfolio_service=portfolio_mock)
        ctx = await service.assemble_ai_context(uid)

        assert ctx.portfolio.data_status == "DELAYED"
        assert ctx.data_status == "DELAYED"

    @pytest.mark.asyncio
    async def test_yfinance_source_is_never_mislabeled_as_live(self) -> None:
        """FinEx rule: yfinance data is at most DELAYED and must never be represented as LIVE."""
        uid = "usr_yfinance_rule"
        pid = "port_yfinance"
        p = _make_sample_portfolio(pid, uid, "YFinance Fund", 5000.0, 4000.0)

        h = MagicMock()
        h.symbol = "AAPL"
        h.name = "Apple Inc."
        h.quantity = 10.0
        h.current_value = 1800.0
        h.asset_class = AssetClass.EQUITY
        h.sector = "Technology"
        h.quote_source = "yfinance"
        h.quote_timestamp = None
        h.is_stale = False

        summary_mock = MagicMock()
        summary_mock.portfolio_id = pid
        summary_mock.total_value = 1800.0
        summary_mock.total_cost = 1500.0
        summary_mock.total_gain_loss = 300.0
        summary_mock.total_gain_loss_pct = 20.0
        summary_mock.quote_source = "yfinance"
        summary_mock.quote_timestamp = None
        summary_mock.data_status = "LIVE"  # Attempt to claim LIVE for yfinance
        summary_mock.asset_allocation = []
        summary_mock.sector_allocation = []

        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(return_value=[p])
        portfolio_mock.list_holdings = AsyncMock(return_value=[h])
        portfolio_mock.get_portfolio_summary = AsyncMock(return_value=summary_mock)

        service = AIContextService(portfolio_service=portfolio_mock)
        ctx = await service.assemble_ai_context(uid)

        assert ctx.portfolio.quote_source == "yfinance"
        assert ctx.portfolio.data_status == "DELAYED"
        assert ctx.data_status == "DELAYED"

    @pytest.mark.asyncio
    async def test_unverifiable_valuation_marked_unavailable(self) -> None:
        """When summary cannot refresh and stored totals are shown, data_status is UNAVAILABLE."""
        uid = "usr_unverifiable"
        pid = "port_unverifiable"
        p = _make_sample_portfolio(pid, uid, "Unrefreshed Fund", 5000.0, 4000.0)

        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(return_value=[p])
        portfolio_mock.list_holdings = AsyncMock(return_value=_make_sample_holdings(pid, uid))
        portfolio_mock.get_portfolio_summary = AsyncMock(
            side_effect=RuntimeError("Market quote provider offline")
        )

        service = AIContextService(portfolio_service=portfolio_mock)
        ctx = await service.assemble_ai_context(uid)

        assert ctx.portfolio.data_status == "UNAVAILABLE"
        assert ctx.data_status == "UNAVAILABLE"
        assert ctx.portfolio.portfolios[0].data_status == "UNAVAILABLE"


class TestAIContextDecimalMonetaryValuesRegression:
    """
    Finding 3 Regression:
    Ensures all monetary context fields and aggregations use Python Decimal,
    preserving exact precision across multiple holdings, while analytics ratios
    remain float at permitted boundaries.
    """

    @pytest.mark.asyncio
    async def test_monetary_fields_are_decimal_instances(self) -> None:
        """Every monetary field on summary, item, and holding contexts is Decimal."""
        uid = "usr_decimal_types"
        pid = "port_dec_types"
        p = _make_sample_portfolio(pid, uid, "Decimal Fund", 12500.50, 10000.00)

        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(return_value=[p])
        portfolio_mock.list_holdings = AsyncMock(return_value=_make_sample_holdings(pid, uid))
        portfolio_mock.get_portfolio_summary = AsyncMock(
            return_value=_make_sample_portfolio_summary(pid, 12500.50, 10000.00)
        )

        service = AIContextService(portfolio_service=portfolio_mock)
        ctx = await service.assemble_portfolio_context(uid)

        # 1. Summary monetary fields
        assert isinstance(ctx.total_portfolio_value, Decimal)
        assert isinstance(ctx.total_cost, Decimal)
        assert isinstance(ctx.total_gain_loss, Decimal)
        assert ctx.total_portfolio_value == Decimal("12500.50")
        assert ctx.total_cost == Decimal("10000.00")
        assert ctx.total_gain_loss == Decimal("2500.50")

        # 2. Item monetary fields
        port_item = ctx.portfolios[0]
        assert isinstance(port_item.total_value, Decimal)
        assert isinstance(port_item.total_cost, Decimal)
        assert isinstance(port_item.total_gain_loss, Decimal)
        assert port_item.total_value == Decimal("12500.50")
        assert port_item.total_cost == Decimal("10000.00")
        assert port_item.total_gain_loss == Decimal("2500.50")

        # 3. Holding monetary fields
        holding = port_item.top_holdings[0]
        assert isinstance(holding.quantity, Decimal)
        assert isinstance(holding.current_value, Decimal)
        assert holding.current_value == Decimal("9000.00")

        # 4. Allocation monetary fields
        alloc = port_item.asset_allocation[0]
        assert isinstance(alloc.value, Decimal)
        assert alloc.value == Decimal("9000.00")

        # 5. Analytics boundary: percentages and ratios remain float
        assert isinstance(ctx.total_gain_loss_pct, float)
        assert isinstance(port_item.total_gain_loss_pct, float)
        assert isinstance(holding.weight_pct, float)
        assert isinstance(alloc.percentage, float)

    @pytest.mark.asyncio
    async def test_precision_preserved_across_holdings_aggregation(self) -> None:
        """Aggregating exact cents produces exact Decimal sum with zero float drift."""
        uid = "usr_precision_sum"
        p1 = _make_sample_portfolio("p1", uid, "Fund 1", 1234.56, 1000.12)
        p2 = _make_sample_portfolio("p2", uid, "Fund 2", 8765.43, 8000.87)

        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(return_value=[p1, p2])
        portfolio_mock.list_holdings = AsyncMock(return_value=[])
        portfolio_mock.get_portfolio_summary = AsyncMock(
            side_effect=lambda pid, _: (
                _make_sample_portfolio_summary("p1", 1234.56, 1000.12)
                if pid == "p1"
                else _make_sample_portfolio_summary("p2", 8765.43, 8000.87)
            )
        )

        service = AIContextService(portfolio_service=portfolio_mock)
        ctx = await service.assemble_portfolio_context(uid)

        # 1234.56 + 8765.43 = 9999.99 exactly
        assert ctx.total_portfolio_value == Decimal("9999.99")
        # 1000.12 + 8000.87 = 9000.99 exactly
        assert ctx.total_cost == Decimal("9000.99")
        # 9999.99 - 9000.99 = 999.00
        assert ctx.total_gain_loss == Decimal("999.00")

    @pytest.mark.asyncio
    async def test_pydantic_json_serialization_compatibility(self) -> None:
        """Pydantic model_dump_json and model_dump serialize Decimal fields deterministically."""
        uid = "usr_serialization"
        pid = "port_ser"
        p = _make_sample_portfolio(pid, uid, "Ser Fund", 12500.50, 10000.00)

        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(return_value=[p])
        portfolio_mock.list_holdings = AsyncMock(return_value=_make_sample_holdings(pid, uid))
        portfolio_mock.get_portfolio_summary = AsyncMock(
            return_value=_make_sample_portfolio_summary(pid, 12500.50, 10000.00)
        )

        service = AIContextService(
            portfolio_service=portfolio_mock,
            goal_service=MagicMock(list_goals=MagicMock(return_value=[])),
            risk_repository=_mock_risk_repository(),
            user_repository=MagicMock(get_profile=MagicMock(return_value=None)),
        )

        ctx = await service.assemble_ai_context(uid)

        # model_dump preserves Python Decimal instances
        dumped = ctx.model_dump()
        assert isinstance(dumped["portfolio"]["total_portfolio_value"], Decimal)

        # model_dump_json produces valid JSON string with decimal strings
        json_str = ctx.model_dump_json()
        assert (
            '"total_portfolio_value":"12500.50"' in json_str
            or '"total_portfolio_value":12500.5' in json_str
        )


class TestAIContextGoalScopeContract:
    """
    Finding 4 Regression:
    Ensures S5-LI01 interacts with GoalService exclusively through its read-only methods
    (list_goals, list_contributions, calculate_goal_progress) and performs zero mutations.
    """

    @pytest.mark.asyncio
    async def test_goal_service_read_only_interaction_only(self) -> None:
        """assemble_goal_context only calls read-only methods and never invokes write methods."""
        uid = "usr_goal_readonly"
        goal_mock = MagicMock()
        sample_goal = _make_sample_goal("g1", "Retirement 2050")
        goal_mock.list_goals = MagicMock(return_value=[sample_goal])
        goal_mock.list_contributions = MagicMock(return_value=[])
        goal_mock.calculate_goal_progress = MagicMock(
            return_value=_make_sample_goal_progress("g1", "Retirement 2050")
        )

        service = AIContextService(
            portfolio_service=MagicMock(list_portfolios=AsyncMock(return_value=[])),
            goal_service=goal_mock,
            risk_repository=_mock_risk_repository(),
            user_repository=MagicMock(get_profile=MagicMock(return_value=None)),
        )

        ctx = await service.assemble_ai_context(uid)

        # Verify only read-only methods were called
        goal_mock.list_goals.assert_called_once_with(uid)
        goal_mock.list_contributions.assert_called_once_with(uid, "g1")
        goal_mock.calculate_goal_progress.assert_called_once()

        # Mutating methods must NOT exist on AIContextService and never called on GoalService
        assert (
            not hasattr(goal_mock, "record_contribution")
            or not goal_mock.record_contribution.called
        )
        assert not hasattr(goal_mock, "create_goal") or not goal_mock.create_goal.called
        assert ctx.goals.status == "AVAILABLE"


class TestAIContextEdgeCoverage:
    """Coverage hardening for helpers, data validation, and concurrency exceptions."""

    def test_decimal_conversion_helpers(self) -> None:
        """_to_decimal and _to_quantity_decimal parse None, Decimal, int, float, and str."""
        assert _to_decimal(None) == Decimal("0.00")
        assert _to_decimal(Decimal("12.34")) == Decimal("12.34")
        assert _to_decimal(10) == Decimal("10.00")
        assert _to_decimal("99.95") == Decimal("99.95")
        assert _to_decimal(12.3456) == Decimal("12.35")

        assert _to_quantity_decimal(None) == Decimal("0.0000")
        assert _to_quantity_decimal(Decimal("10.1234")) == Decimal("10.1234")
        assert _to_quantity_decimal(5) == Decimal("5.0000")
        assert _to_quantity_decimal("25.5") == Decimal("25.5000")
        assert _to_quantity_decimal(1.23456) == Decimal("1.2346")

    def test_risk_assessment_validation_edge_cases(self) -> None:
        """_risk_context_from_assessment strictly validates types, ranges, and structures."""
        # 1. Score is boolean
        with pytest.raises(ValueError, match="finite number from 0 to 100"):
            _risk_context_from_assessment({"score": True}, [])

        # 2. Score is non-numeric string
        with pytest.raises(ValueError, match="finite number from 0 to 100"):
            _risk_context_from_assessment({"score": "not_a_number"}, [])

        # 3. Empty string risk category
        with pytest.raises(ValueError, match="non-empty string"):
            _risk_context_from_assessment({"risk_profile": "   "}, [])

        # 4. Empty questionnaire version
        with pytest.raises(ValueError, match="non-empty string"):
            _risk_context_from_assessment(
                {"score": 50.0, "risk_profile": "BALANCED", "questionnaire_version": "   "}, []
            )

        # 5. Non-dict dimensions
        with pytest.raises(ValueError, match="string-keyed object"):
            _risk_context_from_assessment(
                {
                    "score": 50.0,
                    "risk_profile": "BALANCED",
                    "dimension_scores": ["not", "a", "dict"],
                },
                [],
            )

    @pytest.mark.asyncio
    async def test_cancellation_and_base_exception_propagation(self) -> None:
        """CancelledError and BaseException are propagated directly out of gather."""
        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(side_effect=asyncio.CancelledError())

        service = AIContextService(
            portfolio_service=portfolio_mock,
            goal_service=MagicMock(list_goals=MagicMock(return_value=[])),
            risk_repository=_mock_risk_repository(),
            user_repository=MagicMock(get_profile=MagicMock(return_value=None)),
        )

        with pytest.raises(asyncio.CancelledError):
            await service.assemble_ai_context("usr_cancel")

    @pytest.mark.asyncio
    async def test_multi_source_quote_aggregation(self) -> None:
        """Holdings with multiple quote sources aggregate into a sorted comma-separated string."""
        uid = "usr_multi_source"
        pid = "port_multi_src"
        p = _make_sample_portfolio(pid, uid, "Multi Source Fund", 5000.0, 4000.0)

        h1 = MagicMock()
        h1.symbol = "AAPL"
        h1.name = "Apple Inc."
        h1.quantity = 10.0
        h1.current_value = 2500.0
        h1.asset_class = AssetClass.EQUITY
        h1.sector = "Technology"
        h1.quote_source = "ProviderBeta"
        h1.quote_timestamp = datetime(2026, 11, 30, 9, 0, tzinfo=timezone.utc)
        h1.is_stale = False

        h2 = MagicMock()
        h2.symbol = "MSFT"
        h2.name = "Microsoft Corp."
        h2.quantity = 10.0
        h2.current_value = 2500.0
        h2.asset_class = AssetClass.EQUITY
        h2.sector = "Technology"
        h2.quote_source = "ProviderAlpha"
        h2.quote_timestamp = datetime(2026, 11, 30, 9, 30, tzinfo=timezone.utc)
        h2.is_stale = False

        summary_mock = MagicMock()
        summary_mock.portfolio_id = pid
        summary_mock.total_value = 5000.0
        summary_mock.total_cost = 4000.0
        summary_mock.total_gain_loss = 1000.0
        summary_mock.total_gain_loss_pct = 25.0
        summary_mock.quote_source = None  # None on summary -> derived from holdings
        summary_mock.quote_timestamp = None
        summary_mock.data_status = "LIVE"
        summary_mock.asset_allocation = []
        summary_mock.sector_allocation = []

        portfolio_mock = MagicMock()
        portfolio_mock.list_portfolios = AsyncMock(return_value=[p])
        portfolio_mock.list_holdings = AsyncMock(return_value=[h1, h2])
        portfolio_mock.get_portfolio_summary = AsyncMock(return_value=summary_mock)

        service = AIContextService(portfolio_service=portfolio_mock)
        ctx = await service.assemble_ai_context(uid)

        # Multi sources aggregated and sorted: "ProviderAlpha, ProviderBeta"
        assert ctx.portfolio.quote_source == "ProviderAlpha, ProviderBeta"
        # Max timestamp: 9:30
        assert ctx.portfolio.quote_timestamp == datetime(2026, 11, 30, 9, 30, tzinfo=timezone.utc)
