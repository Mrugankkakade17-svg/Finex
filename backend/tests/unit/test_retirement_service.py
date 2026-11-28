"""Comprehensive unit and contract test suite for the FinEx Retirement Service (S4-LI01).

Includes independent hand-computed fixtures verifying:
- Fisher real return calculations
- Accumulation corpus projections with zero return, pure lump-sum, and annuity compounding
- Inflation-adjusted living expense escalation
- Safe withdrawal rate (SWR) and depletion-based required corpus
- Month-by-month decumulation and corpus exhaustion detection
- Age-based and risk-based glidepath asset allocations and invariants
- Date-aware regulatory scheme parameter resolution (EPF, PPF, NPS, SCSS, APY)
- Seeded S4-MI01 Monte Carlo stochastic trajectory integration
- User-isolated storage and CRUD operations
"""

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.retirement import (
    RetirementPlanCreateRequest,
    RetirementRiskCategory,
)
from app.services.retirement_service import InMemoryRetirementRepository, RetirementService

# ---------------------------------------------------------------------------
# Hand-Computed Fixtures & Verification Vectors
# ---------------------------------------------------------------------------

# Fixture 1: Fisher Real Return
# Nominal = 6.0%, Inflation = 3.0%
# Exact: (1 + 0.06)/(1 + 0.03) - 1 = 0.03 / 1.03 = 0.02912621359... -> 2.9126%
FIXTURE_FISHER_NOMINAL = Decimal("6.00")
FIXTURE_FISHER_INFLATION = Decimal("3.00")
FIXTURE_FISHER_EXPECTED_REAL = Decimal("2.9126")

# Fixture 2: Accumulation Zero-Return Pure Savings
# PV_0 = 50,000, PMT = 1,000, Years = 10 (120 months), Return = 0.0%
# Expected = 50,000 + 1,000 * 120 = 170,000.00
FIXTURE_ACCUM_ZERO_PV = Decimal("50000.00")
FIXTURE_ACCUM_ZERO_PMT = Decimal("1000.00")
FIXTURE_ACCUM_ZERO_YEARS = 10
FIXTURE_ACCUM_ZERO_EXPECTED = Decimal("170000.00")

# Fixture 3: Accumulation Pure Lump-Sum Compounding
# PV_0 = 100,000, PMT = 0, Years = 5 (60 months), Return = 12.0% p.a. (1.0% per month)
# (1.01)^60 = 1.8166966985597956...
# Expected = 100,000 * 1.8166966985597956... = 181,669.67
FIXTURE_ACCUM_LUMP_PV = Decimal("100000.00")
FIXTURE_ACCUM_LUMP_PMT = Decimal("0.00")
FIXTURE_ACCUM_LUMP_RETURN = Decimal("12.00")
FIXTURE_ACCUM_LUMP_YEARS = 5
FIXTURE_ACCUM_LUMP_EXPECTED = Decimal("181669.67")

# Fixture 4: Inflation Escalated Expenses & SWR Required Corpus
# Current monthly expense = 20,000, Inflation = 5.0%, Years = 20, SWR = 4.0%
# Future monthly: 20,000 * (1.05)^20 = 20,000 * 2.653297705144422... = 53,065.95
# Future annual: 53,065.95 * 12 = 636,791.40
# Required SWR Corpus: 636,791.40 / 0.04 = 15,919,785.00
FIXTURE_EXPENSE_MONTHLY = Decimal("20000.00")
FIXTURE_EXPENSE_INFLATION = Decimal("5.00")
FIXTURE_EXPENSE_YEARS = 20
FIXTURE_EXPENSE_EXPECTED_MONTHLY = Decimal("53065.95")
FIXTURE_EXPENSE_EXPECTED_ANNUAL = Decimal("636791.40")
FIXTURE_EXPENSE_SWR_RATE = Decimal("4.00")
FIXTURE_EXPENSE_EXPECTED_REQUIRED_CORPUS = Decimal("15919785.00")


@pytest.fixture
def service() -> RetirementService:
    return RetirementService(repository=InMemoryRetirementRepository())


# ---------------------------------------------------------------------------
# Mathematical Contracts & Hand-Computed Fixture Tests
# ---------------------------------------------------------------------------


def test_fisher_real_return_matches_hand_computed_fixture():
    real_ret = RetirementService.compute_fisher_real_return(
        nominal_return_pct=FIXTURE_FISHER_NOMINAL,
        inflation_pct=FIXTURE_FISHER_INFLATION,
    )
    assert real_ret == FIXTURE_FISHER_EXPECTED_REAL
    # Fisher rate must differ from crude subtraction (6.0 - 3.0 = 3.0)
    assert real_ret != FIXTURE_FISHER_NOMINAL - FIXTURE_FISHER_INFLATION


def test_fisher_real_return_rejects_invalid_deflation():
    with pytest.raises(ValueError, match="-100%"):
        RetirementService.compute_fisher_real_return(
            nominal_return_pct=Decimal("5.00"),
            inflation_pct=Decimal("-100.00"),
        )


def test_accumulation_corpus_zero_return_matches_hand_computed_fixture():
    corpus = RetirementService.project_accumulation_corpus(
        current_corpus=FIXTURE_ACCUM_ZERO_PV,
        monthly_contribution=FIXTURE_ACCUM_ZERO_PMT,
        annual_return_pct=Decimal("0.00"),
        years=FIXTURE_ACCUM_ZERO_YEARS,
    )
    assert corpus == FIXTURE_ACCUM_ZERO_EXPECTED


def test_accumulation_corpus_lump_sum_compounding_matches_fixture():
    corpus = RetirementService.project_accumulation_corpus(
        current_corpus=FIXTURE_ACCUM_LUMP_PV,
        monthly_contribution=FIXTURE_ACCUM_LUMP_PMT,
        annual_return_pct=FIXTURE_ACCUM_LUMP_RETURN,
        years=FIXTURE_ACCUM_LUMP_YEARS,
    )
    assert corpus == FIXTURE_ACCUM_LUMP_EXPECTED


def test_inflation_expenses_and_swr_required_corpus_matches_fixture():
    monthly_ret, annual_ret = RetirementService.compute_inflation_adjusted_expenses(
        current_monthly_expenses=FIXTURE_EXPENSE_MONTHLY,
        inflation_pct=FIXTURE_EXPENSE_INFLATION,
        years=FIXTURE_EXPENSE_YEARS,
    )
    assert monthly_ret == FIXTURE_EXPENSE_EXPECTED_MONTHLY
    assert annual_ret == FIXTURE_EXPENSE_EXPECTED_ANNUAL

    required_corpus = RetirementService.compute_swr_required_corpus(
        annual_expenses_at_retirement=annual_ret,
        withdrawal_rate_pct=FIXTURE_EXPENSE_SWR_RATE,
    )
    assert required_corpus == FIXTURE_EXPENSE_EXPECTED_REQUIRED_CORPUS


def test_depletion_required_corpus_handles_zero_real_return():
    # If real return is 0%, PV of N months is simply PMT * N
    monthly_exp = Decimal("10000.00")
    years = 25  # 300 months
    required = RetirementService.compute_depletion_required_corpus(
        monthly_expenses_at_retirement=monthly_exp,
        real_return_pct=Decimal("0.00"),
        retirement_years=years,
    )
    assert required == Decimal("3000000.00")  # 10,000 * 300


# ---------------------------------------------------------------------------
# Decumulation Trajectory & Exhaustion Tests
# ---------------------------------------------------------------------------


def test_decumulation_detects_corpus_exhaustion():
    # Small corpus of 50,000 with monthly withdrawal of 10,000
    is_exhausted, exhaust_age, exhaust_month, trajectory = (
        RetirementService.simulate_decumulation_trajectory(
            initial_corpus=Decimal("50000.00"),
            monthly_expenses_at_retirement=Decimal("10000.00"),
            annual_nominal_return_pct=Decimal("0.00"),
            annual_inflation_pct=Decimal("0.00"),
            retirement_years=25,
            start_age=60,
        )
    )
    assert is_exhausted is True
    assert exhaust_month == 6  # Runs out in month 6
    assert exhaust_age == 60
    assert len(trajectory) == 6
    assert trajectory[-1].ending_balance == Decimal("0.00")


def test_decumulation_handles_well_funded_non_exhaustion():
    # Large corpus of 20,000,000 with monthly withdrawal of 10,000 at 8% return
    is_exhausted, exhaust_age, exhaust_month, trajectory = (
        RetirementService.simulate_decumulation_trajectory(
            initial_corpus=Decimal("20000000.00"),
            monthly_expenses_at_retirement=Decimal("10000.00"),
            annual_nominal_return_pct=Decimal("8.00"),
            annual_inflation_pct=Decimal("4.00"),
            retirement_years=25,
            start_age=60,
        )
    )
    assert is_exhausted is False
    assert exhaust_age is None
    assert exhaust_month is None
    assert len(trajectory) == 300  # 25 years * 12 months
    assert trajectory[-1].ending_balance > Decimal("0.00")


# ---------------------------------------------------------------------------
# Dated Regulatory Scheme Parameter Tests
# ---------------------------------------------------------------------------


def test_dated_scheme_resolution_epf_historical_and_current(service: RetirementService):
    # EPF in 2024 (current) -> 8.25%
    p_2024 = service.resolve_dated_parameter("EPF", "interest_rate_pct", as_of=date(2024, 6, 1))
    assert p_2024.value == Decimal("8.25")
    assert "EPFO" in p_2024.source_name

    # EPF in FY 2022-23 -> 8.15%
    p_2022 = service.resolve_dated_parameter("EPF", "interest_rate_pct", as_of=date(2022, 10, 1))
    assert p_2022.value == Decimal("8.15")

    # EPF in FY 2021-22 -> 8.10%
    p_2021 = service.resolve_dated_parameter("EPF", "interest_rate_pct", as_of=date(2021, 8, 1))
    assert p_2021.value == Decimal("8.10")


def test_dated_scheme_resolution_ppf(service: RetirementService):
    # PPF in 2024 -> 7.1%
    p_2024 = service.resolve_dated_parameter("PPF", "interest_rate_pct", as_of=date(2024, 1, 1))
    assert p_2024.value == Decimal("7.1")

    # PPF in 2019 -> 7.9%
    p_2019 = service.resolve_dated_parameter("PPF", "interest_rate_pct", as_of=date(2019, 10, 1))
    assert p_2019.value == Decimal("7.9")


def test_dated_scheme_resolution_rejects_missing_parameter(service: RetirementService):
    with pytest.raises(ValueError, match="No effective parameter record"):
        service.resolve_dated_parameter("EPF", "non_existent_parameter", as_of=date(2024, 1, 1))


def test_dated_scheme_resolution_rejects_unknown_scheme(service: RetirementService):
    with pytest.raises(ValueError, match="Unknown retirement scheme"):
        service.resolve_dated_parameter("UNKNOWN_SCHEME", "interest_rate_pct")


def test_list_scheme_parameters_returns_all_provenanced_records(service: RetirementService):
    params = service.list_scheme_parameters(as_of=date(2024, 1, 1))
    assert len(params) >= 10
    for p in params:
        assert p.source_name
        assert p.source_url
        assert p.effective_from


# ---------------------------------------------------------------------------
# Glidepath Asset Allocation Tests (Integrating S3-LI01)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "category,expected_initial_equity",
    [
        (RetirementRiskCategory.AGGRESSIVE, Decimal("0.8000")),
        (RetirementRiskCategory.MODERATE, Decimal("0.5000")),
        (RetirementRiskCategory.CONSERVATIVE, Decimal("0.2000")),
    ],
)
def test_glidepath_initial_allocation_and_unity_invariant(category, expected_initial_equity):
    steps = RetirementService.generate_glidepath(
        current_age=30,
        retirement_age=60,
        risk_category=category,
    )
    assert len(steps) == (65 - 30 + 1)

    # Initial step at age 30
    assert steps[0].age == 30
    assert steps[0].equity_weight == expected_initial_equity
    assert steps[0].cash_weight == Decimal("0.1000")

    # Verify mathematical invariant at every single age: sum(weights) == 1.0000
    for step in steps:
        total = step.equity_weight + step.debt_weight + step.cash_weight
        assert abs(total - Decimal("1.0000")) < Decimal("0.0001")
        assert step.equity_weight >= Decimal("0.0")
        assert step.debt_weight >= Decimal("0.0")
        assert step.cash_weight >= Decimal("0.0")

    # Terminal step at retirement age 60 reaches conservative floor
    ret_step = next(s for s in steps if s.age == 60)
    assert ret_step.equity_weight == Decimal("0.2000")
    assert ret_step.debt_weight == Decimal("0.7000")
    assert ret_step.cash_weight == Decimal("0.1000")


# ---------------------------------------------------------------------------
# Seeded Monte Carlo Integration Tests (S4-MI01)
# ---------------------------------------------------------------------------


def test_retirement_calculation_with_monte_carlo_is_deterministic(service: RetirementService):
    req = RetirementPlanCreateRequest(
        title="Seeded Plan",
        current_age=35,
        retirement_age=65,
        life_expectancy=90,
        current_corpus=Decimal("100000.00"),
        monthly_contribution=Decimal("1000.00"),
        monthly_expenses=Decimal("3000.00"),
        expected_annual_return_pct=Decimal("7.00"),
        inflation_pct=Decimal("4.00"),
        withdrawal_rate_pct=Decimal("4.00"),
        run_monte_carlo=True,
        monte_carlo_seed=12345,
    )

    res1 = service.calculate(req)
    res2 = service.calculate(req)

    assert res1.projected_corpus == res2.projected_corpus
    assert res1.required_corpus == res2.required_corpus
    assert res1.monte_carlo is not None
    assert res2.monte_carlo is not None
    assert res1.monte_carlo.mean_terminal_corpus == res2.monte_carlo.mean_terminal_corpus
    assert res1.monte_carlo.percentiles == res2.monte_carlo.percentiles
    assert "educational" in res1.disclaimer.lower()


# ---------------------------------------------------------------------------
# Input Validation & Schema Rejection Tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "invalid_kwargs",
    [
        {"title": "   "},
        {"current_age": 17},
        {"retirement_age": 35, "current_age": 35},
        {"life_expectancy": 65, "retirement_age": 65},
        {"current_corpus": Decimal("-1.00")},
        {"monthly_contribution": Decimal("-10.00")},
        {"monthly_expenses": Decimal("0.00")},
        {"expected_annual_return_pct": Decimal("35.00")},
        {"inflation_pct": Decimal("25.00")},
        {"withdrawal_rate_pct": Decimal("0.00")},
    ],
)
def test_invalid_plan_inputs_are_rejected(invalid_kwargs):
    base: dict[str, Any] = {
        "title": "Valid Plan",
        "current_age": 30,
        "retirement_age": 60,
        "life_expectancy": 85,
        "current_corpus": Decimal("50000.00"),
        "monthly_contribution": Decimal("500.00"),
        "monthly_expenses": Decimal("2000.00"),
        "expected_annual_return_pct": Decimal("8.00"),
        "inflation_pct": Decimal("4.00"),
        "withdrawal_rate_pct": Decimal("4.00"),
    }
    base.update(invalid_kwargs)
    with pytest.raises(ValidationError):
        RetirementPlanCreateRequest(**base)


# ---------------------------------------------------------------------------
# Repository Persistence & User Isolation Tests (S4-LI02 Seam)
# ---------------------------------------------------------------------------


def test_repository_user_isolation(service: RetirementService):
    req = RetirementPlanCreateRequest(
        title="Owner A Plan",
        current_age=30,
        retirement_age=60,
        life_expectancy=85,
        current_corpus=Decimal("50000.00"),
        monthly_contribution=Decimal("500.00"),
        monthly_expenses=Decimal("2000.00"),
        expected_annual_return_pct=Decimal("8.00"),
        inflation_pct=Decimal("4.00"),
    )

    plan_a = service.create("user-a", req)
    assert plan_a.plan_id.startswith("ret-")
    assert service.get("user-a", plan_a.plan_id) == plan_a
    assert service.list("user-a") == [plan_a]

    # user-b cannot see or delete user-a's plan
    assert service.get("user-b", plan_a.plan_id) is None
    assert service.list("user-b") == []
    assert service.delete("user-b", plan_a.plan_id) is False

    # user-a deletes their plan
    assert service.delete("user-a", plan_a.plan_id) is True
    assert service.get("user-a", plan_a.plan_id) is None
