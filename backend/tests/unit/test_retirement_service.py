"""Comprehensive unit and contract test suite for the FinEx Retirement Service (S4-LI01).

Includes independent hand-computed fixtures verifying:
- Fisher real return calculations
- Accumulation corpus projections with zero return, pure lump-sum, and annuity compounding
- Inflation-adjusted living expense escalation
- Safe withdrawal rate (SWR) and depletion-based required corpus
- Month-by-month decumulation and corpus exhaustion detection with exact boundaries
- Age-based and risk-based glidepath asset allocations and invariants
- Date-aware regulatory scheme parameter resolution with overlap and interval validation
- Seeded S4-MI01 Monte Carlo stochastic trajectory integration (including seed 0)
- Reference dataset parity between canonical locations
- User-isolated storage and CRUD operations
"""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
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
# PV_0 = 100,000, PMT = 0, Years = 5 (60 months), Return = 12.0% p.a.
# Under EAR (effective_rate=True, default): (1.12)^5 = 1.7623416832... -> 176,234.17
# Under Nominal APR (effective_rate=False): (1.01)^60 = 1.8166966985... -> 181,669.67
FIXTURE_ACCUM_LUMP_PV = Decimal("100000.00")
FIXTURE_ACCUM_LUMP_PMT = Decimal("0.00")
FIXTURE_ACCUM_LUMP_RETURN = Decimal("12.00")
FIXTURE_ACCUM_LUMP_YEARS = 5
FIXTURE_ACCUM_LUMP_EXPECTED = Decimal("176234.17")
FIXTURE_ACCUM_LUMP_EXPECTED_NOMINAL = Decimal("181669.67")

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

# Fixture 5: Annuity-Due Accumulation (Both Initial Corpus and Monthly Savings)
# PV_0 = 10,000, PMT = 1,000, Years = 1 (12 months), Return = 12.0% p.a.
# Under EAR (effective_rate=True, default):
#   Lump-sum FV: 10,000 * 1.12 = 11,200.00
#   Annuity-due FV: 1,000 * (1 + r_m) * (0.12) / r_m = 12,766.50
#   Total FV = 11,200.00 + 12,766.50 = 23,966.50
# Under Nominal APR (effective_rate=False):
#   Lump-sum FV: 10,000 * (1.01)^12 = 11,268.2503
#   Annuity-due FV: 1,000 * 1.01 * ((1.01)^12 - 1) / 0.01 = 12,809.3280
#   Total FV = 11,268.2503 + 12,809.3280 = 24,077.58
FIXTURE_ANNUITY_PV = Decimal("10000.00")
FIXTURE_ANNUITY_PMT = Decimal("1000.00")
FIXTURE_ANNUITY_RETURN = Decimal("12.00")
FIXTURE_ANNUITY_YEARS = 1
FIXTURE_ANNUITY_EXPECTED = Decimal("23966.50")
FIXTURE_ANNUITY_EXPECTED_NOMINAL = Decimal("24077.58")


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


def test_fisher_real_return_zero_and_negative_real_rates():
    # Equal rates => exactly 0.0000%
    assert RetirementService.compute_fisher_real_return(
        nominal_return_pct=Decimal("5.00"),
        inflation_pct=Decimal("5.00"),
    ) == Decimal("0.0000")

    # Zero inflation => nominal rate unchanged
    assert RetirementService.compute_fisher_real_return(
        nominal_return_pct=Decimal("8.50"),
        inflation_pct=Decimal("0.00"),
    ) == Decimal("8.5000")

    # Inflation higher than return => negative real rate
    # (1 + 0.04) / (1 + 0.06) - 1 = 1.04 / 1.06 - 1 = -0.0188679... -> -1.8868%
    assert RetirementService.compute_fisher_real_return(
        nominal_return_pct=Decimal("4.00"),
        inflation_pct=Decimal("6.00"),
    ) == Decimal("-1.8868")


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


def test_accumulation_corpus_lump_sum_matches_hand_computed_fixture():
    # Test default Effective Annual Rate (EAR) mode
    corpus_ear = RetirementService.project_accumulation_corpus(
        current_corpus=FIXTURE_ACCUM_LUMP_PV,
        monthly_contribution=FIXTURE_ACCUM_LUMP_PMT,
        annual_return_pct=FIXTURE_ACCUM_LUMP_RETURN,
        years=FIXTURE_ACCUM_LUMP_YEARS,
    )
    assert corpus_ear == FIXTURE_ACCUM_LUMP_EXPECTED

    # Test optional Nominal APR mode
    corpus_nom = RetirementService.project_accumulation_corpus(
        current_corpus=FIXTURE_ACCUM_LUMP_PV,
        monthly_contribution=FIXTURE_ACCUM_LUMP_PMT,
        annual_return_pct=FIXTURE_ACCUM_LUMP_RETURN,
        years=FIXTURE_ACCUM_LUMP_YEARS,
        effective_rate=False,
    )
    assert corpus_nom == FIXTURE_ACCUM_LUMP_EXPECTED_NOMINAL


def test_accumulation_corpus_annuity_due_with_both_pv_and_pmt():
    # Test default Effective Annual Rate (EAR) mode
    corpus_ear = RetirementService.project_accumulation_corpus(
        current_corpus=FIXTURE_ANNUITY_PV,
        monthly_contribution=FIXTURE_ANNUITY_PMT,
        annual_return_pct=FIXTURE_ANNUITY_RETURN,
        years=FIXTURE_ANNUITY_YEARS,
    )
    assert corpus_ear == FIXTURE_ANNUITY_EXPECTED

    # Test optional Nominal APR mode
    corpus_nom = RetirementService.project_accumulation_corpus(
        current_corpus=FIXTURE_ANNUITY_PV,
        monthly_contribution=FIXTURE_ANNUITY_PMT,
        annual_return_pct=FIXTURE_ANNUITY_RETURN,
        years=FIXTURE_ANNUITY_YEARS,
        effective_rate=False,
    )
    assert corpus_nom == FIXTURE_ANNUITY_EXPECTED_NOMINAL


def test_accumulation_corpus_effective_annual_rate_mode():
    # With effective_rate=True: r_m = (1 + 0.12)^(1/12) - 1
    # For PV=100,000, PMT=0, Years=1: (1 + r_m)^12 = 1.12, so FV = 112,000.00
    corpus = RetirementService.project_accumulation_corpus(
        current_corpus=Decimal("100000.00"),
        monthly_contribution=Decimal("0.00"),
        annual_return_pct=Decimal("12.00"),
        years=1,
        effective_rate=True,
    )
    assert corpus == Decimal("112000.00")


def test_accumulation_corpus_boundary_conditions():
    # 0 years => current corpus returned
    assert RetirementService.project_accumulation_corpus(
        current_corpus=Decimal("25000.00"),
        monthly_contribution=Decimal("1000.00"),
        annual_return_pct=Decimal("10.00"),
        years=0,
    ) == Decimal("25000.00")

    # Negative years => ValueError
    with pytest.raises(ValueError, match="non-negative"):
        RetirementService.project_accumulation_corpus(
            current_corpus=Decimal("10000.00"),
            monthly_contribution=Decimal("1000.00"),
            annual_return_pct=Decimal("10.00"),
            years=-1,
        )


def test_inflation_adjusted_expenses_matches_hand_computed_fixture():
    m_exp, a_exp = RetirementService.compute_inflation_adjusted_expenses(
        current_monthly_expenses=FIXTURE_EXPENSE_MONTHLY,
        inflation_pct=FIXTURE_EXPENSE_INFLATION,
        years=FIXTURE_EXPENSE_YEARS,
    )
    assert m_exp == FIXTURE_EXPENSE_EXPECTED_MONTHLY
    assert a_exp == FIXTURE_EXPENSE_EXPECTED_ANNUAL


def test_swr_required_corpus_matches_hand_computed_fixture():
    required = RetirementService.compute_swr_required_corpus(
        annual_expenses_at_retirement=FIXTURE_EXPENSE_EXPECTED_ANNUAL,
        withdrawal_rate_pct=FIXTURE_EXPENSE_SWR_RATE,
    )
    assert required == FIXTURE_EXPENSE_EXPECTED_REQUIRED_CORPUS


def test_swr_required_corpus_rejects_non_positive_rate():
    with pytest.raises(ValueError, match="strictly positive"):
        RetirementService.compute_swr_required_corpus(
            annual_expenses_at_retirement=Decimal("100000.00"),
            withdrawal_rate_pct=Decimal("0.00"),
        )


def test_depletion_required_corpus_annuity_due_pv():
    # 20 years, monthly expenses = 10,000, real return = 0%
    # PV = 10,000 * 240 = 2,400,000.00
    depletion_zero = RetirementService.compute_depletion_required_corpus(
        monthly_expenses_at_retirement=Decimal("10000.00"),
        real_return_pct=Decimal("0.00"),
        retirement_years=20,
    )
    assert depletion_zero == Decimal("2400000.00")

    # Positive real return decreases required corpus below pure undiscounted sum
    depletion_pos = RetirementService.compute_depletion_required_corpus(
        monthly_expenses_at_retirement=Decimal("10000.00"),
        real_return_pct=Decimal("3.00"),
        retirement_years=20,
    )
    assert depletion_pos < Decimal("2400000.00")
    assert depletion_pos > Decimal("1000000.00")

    # Negative real return increases required corpus above pure undiscounted sum
    depletion_neg = RetirementService.compute_depletion_required_corpus(
        monthly_expenses_at_retirement=Decimal("10000.00"),
        real_return_pct=Decimal("-2.00"),
        retirement_years=20,
    )
    assert depletion_neg > Decimal("2400000.00")


# ---------------------------------------------------------------------------
# Decumulation Trajectory & Exact Exhaustion Boundary Tests (Finding D)
# ---------------------------------------------------------------------------


def test_decumulation_exhaustion_exact_equal_first_withdrawal():
    # Case 1: Initial balance exactly equals monthly withdrawal
    is_ex, age, month, traj = RetirementService.simulate_decumulation_trajectory(
        initial_corpus=Decimal("10000.00"),
        monthly_expenses_at_retirement=Decimal("10000.00"),
        annual_nominal_return_pct=Decimal("0.00"),
        annual_inflation_pct=Decimal("0.00"),
        retirement_years=10,
        start_age=60,
    )
    assert is_ex is True
    assert month == 1
    assert age == 60
    assert len(traj) == 1
    assert traj[0].starting_balance == Decimal("10000.00")
    assert traj[0].contribution_or_withdrawal == Decimal("-10000.00")
    assert traj[0].ending_balance == Decimal("0.00")


def test_decumulation_exhaustion_smaller_than_first_withdrawal():
    # Case 2: Initial balance smaller than first withdrawal
    is_ex, age, month, traj = RetirementService.simulate_decumulation_trajectory(
        initial_corpus=Decimal("4000.00"),
        monthly_expenses_at_retirement=Decimal("10000.00"),
        annual_nominal_return_pct=Decimal("5.00"),
        annual_inflation_pct=Decimal("3.00"),
        retirement_years=10,
        start_age=60,
    )
    assert is_ex is True
    assert month == 1
    assert age == 60
    assert len(traj) == 1
    assert traj[0].starting_balance == Decimal("4000.00")
    assert traj[0].contribution_or_withdrawal == Decimal("-4000.00")
    assert traj[0].ending_balance == Decimal("0.00")


def test_decumulation_exhaustion_zero_initial_corpus():
    # Case 3: Zero initial corpus
    is_ex, age, month, traj = RetirementService.simulate_decumulation_trajectory(
        initial_corpus=Decimal("0.00"),
        monthly_expenses_at_retirement=Decimal("10000.00"),
        annual_nominal_return_pct=Decimal("5.00"),
        annual_inflation_pct=Decimal("3.00"),
        retirement_years=10,
        start_age=60,
    )
    assert is_ex is True
    assert month == 1
    assert age == 60
    assert len(traj) == 1
    assert traj[0].starting_balance == Decimal("0.00")
    assert traj[0].contribution_or_withdrawal == Decimal("0.00")
    assert traj[0].ending_balance == Decimal("0.00")


def test_decumulation_exhaustion_exact_after_later_withdrawal():
    # Case 4: Zero return, initial corpus = 30,000, monthly withdrawal = 10,000
    # Month 1: 30k - 10k = 20k
    # Month 2: 20k - 10k = 10k
    # Month 3: 10k - 10k = 0k (exact exhaustion in month 3)
    is_ex, age, month, traj = RetirementService.simulate_decumulation_trajectory(
        initial_corpus=Decimal("30000.00"),
        monthly_expenses_at_retirement=Decimal("10000.00"),
        annual_nominal_return_pct=Decimal("0.00"),
        annual_inflation_pct=Decimal("0.00"),
        retirement_years=5,
        start_age=60,
    )
    assert is_ex is True
    assert month == 3
    assert age == 60
    assert len(traj) == 3
    assert traj[2].month == 3
    assert traj[2].starting_balance == Decimal("10000.00")
    assert traj[2].contribution_or_withdrawal == Decimal("-10000.00")
    assert traj[2].ending_balance == Decimal("0.00")


def test_decumulation_partial_withdrawal_at_later_month():
    # Case 5: Zero return, initial corpus = 25,000, monthly withdrawal = 10,000
    # Month 1: 25k - 10k = 15k
    # Month 2: 15k - 10k = 5k
    # Month 3: starts with 5k < 10k -> partial withdrawal -5k, ends at 0
    is_ex, age, month, traj = RetirementService.simulate_decumulation_trajectory(
        initial_corpus=Decimal("25000.00"),
        monthly_expenses_at_retirement=Decimal("10000.00"),
        annual_nominal_return_pct=Decimal("0.00"),
        annual_inflation_pct=Decimal("0.00"),
        retirement_years=5,
        start_age=60,
    )
    assert is_ex is True
    assert month == 3
    assert age == 60
    assert len(traj) == 3
    assert traj[2].starting_balance == Decimal("5000.00")
    assert traj[2].contribution_or_withdrawal == Decimal("-5000.00")
    assert traj[2].ending_balance == Decimal("0.00")


def test_decumulation_balance_remains_positive():
    # Case 6: Large corpus survives the entire horizon
    is_ex, age, month, traj = RetirementService.simulate_decumulation_trajectory(
        initial_corpus=Decimal("10000000.00"),
        monthly_expenses_at_retirement=Decimal("10000.00"),
        annual_nominal_return_pct=Decimal("8.00"),
        annual_inflation_pct=Decimal("4.00"),
        retirement_years=5,
        start_age=60,
    )
    assert is_ex is False
    assert month is None
    assert age is None
    assert len(traj) == 60
    assert traj[-1].ending_balance > Decimal("0.00")


# ---------------------------------------------------------------------------
# Dated Regulatory Parameters & Interval Overlap Validation (Finding A & B)
# ---------------------------------------------------------------------------


def test_dated_scheme_resolution_epf_historical_and_current(service: RetirementService):
    # EPF in FY 2024-25 -> 8.25%
    p_2024 = service.resolve_dated_parameter("EPF", "interest_rate_pct", as_of=date(2024, 6, 1))
    assert p_2024.value == Decimal("8.25")
    assert p_2024.effective_from == "2024-04-01"
    assert p_2024.effective_to == "2025-03-31"

    # EPF in FY 2022-23 -> 8.15%
    p_2022 = service.resolve_dated_parameter("EPF", "interest_rate_pct", as_of=date(2022, 10, 1))
    assert p_2022.value == Decimal("8.15")

    # EPF in FY 2021-22 -> 8.10%
    p_2021 = service.resolve_dated_parameter("EPF", "interest_rate_pct", as_of=date(2021, 8, 1))
    assert p_2021.value == Decimal("8.10")


def test_dated_scheme_resolution_adjacent_non_overlapping_windows(service: RetirementService):
    # Exact start boundary of FY23: 2022-04-01 -> 8.15%
    p_start = service.resolve_dated_parameter("EPF", "interest_rate_pct", as_of=date(2022, 4, 1))
    assert p_start.value == Decimal("8.15")

    # Exact end boundary of FY23: 2023-03-31 -> 8.15%
    p_end = service.resolve_dated_parameter("EPF", "interest_rate_pct", as_of=date(2023, 3, 31))
    assert p_end.value == Decimal("8.15")

    # Next immediate day: 2023-04-01 -> 8.25%
    p_next = service.resolve_dated_parameter("EPF", "interest_rate_pct", as_of=date(2023, 4, 1))
    assert p_next.value == Decimal("8.25")


def test_dated_scheme_resolution_rejects_overlapping_windows(tmp_path: Path):
    # Create reference dataset with overlapping windows for TEST scheme
    corrupt_data = {
        "version": "1.0.0",
        "schemes": [
            {
                "scheme_id": "TEST_SCHEME",
                "parameters": [
                    {
                        "parameter_name": "rate",
                        "value": 7.0,
                        "unit": "PCT",
                        "category": "TEST",
                        "effective_from": "2020-01-01",
                        "effective_to": "2022-12-31",
                        "source_name": "Test",
                        "source_url": "https://example.com",
                    },
                    {
                        "parameter_name": "rate",
                        "value": 8.0,
                        "unit": "PCT",
                        "category": "TEST",
                        "effective_from": "2022-06-01",  # Overlaps with 2020-01-01 -> 2022-12-31!
                        "effective_to": "2024-12-31",
                        "source_name": "Test",
                        "source_url": "https://example.com",
                    },
                ],
            }
        ],
    }
    test_file = tmp_path / "corrupt_schemes.json"
    test_file.write_text(json.dumps(corrupt_data), encoding="utf-8")

    test_service = RetirementService(reference_data_path=test_file)
    with pytest.raises(ValueError, match="Overlapping or duplicate"):
        test_service.resolve_dated_parameter("TEST_SCHEME", "rate", as_of=date(2022, 8, 1))


def test_dated_scheme_resolution_rejects_invalid_date_interval(tmp_path: Path):
    # effective_from is after effective_to
    corrupt_data = {
        "version": "1.0.0",
        "schemes": [
            {
                "scheme_id": "TEST_SCHEME",
                "parameters": [
                    {
                        "parameter_name": "rate",
                        "value": 7.0,
                        "unit": "PCT",
                        "category": "TEST",
                        "effective_from": "2024-01-01",
                        "effective_to": "2020-01-01",  # Invalid!
                        "source_name": "Test",
                        "source_url": "https://example.com",
                    }
                ],
            }
        ],
    }
    test_file = tmp_path / "invalid_interval.json"
    test_file.write_text(json.dumps(corrupt_data), encoding="utf-8")

    test_service = RetirementService(reference_data_path=test_file)
    with pytest.raises(ValueError, match="Invalid effective date range"):
        test_service.resolve_dated_parameter("TEST_SCHEME", "rate", as_of=date(2022, 1, 1))


def test_calculate_propagates_missing_reference_file_error(tmp_path: Path):
    # Finding B: Missing reference file must NOT be silently swallowed into empty list
    non_existent = tmp_path / "does_not_exist.json"
    broken_service = RetirementService(reference_data_path=non_existent)

    req = RetirementPlanCreateRequest(
        title="Test Plan",
        current_age=30,
        retirement_age=60,
        life_expectancy=85,
        current_corpus=Decimal("50000.00"),
        monthly_contribution=Decimal("500.00"),
        monthly_expenses=Decimal("2000.00"),
        expected_annual_return_pct=Decimal("8.00"),
        inflation_pct=Decimal("4.00"),
    )
    with pytest.raises(FileNotFoundError, match="Reference dataset not found"):
        broken_service.calculate(req)


def test_calculate_propagates_corrupt_json_error(tmp_path: Path):
    corrupt_file = tmp_path / "corrupt.json"
    corrupt_file.write_text("{ this is not valid json }", encoding="utf-8")
    broken_service = RetirementService(reference_data_path=corrupt_file)

    req = RetirementPlanCreateRequest(
        title="Test Plan",
        current_age=30,
        retirement_age=60,
        life_expectancy=85,
        current_corpus=Decimal("50000.00"),
        monthly_contribution=Decimal("500.00"),
        monthly_expenses=Decimal("2000.00"),
        expected_annual_return_pct=Decimal("8.00"),
        inflation_pct=Decimal("4.00"),
    )
    with pytest.raises(json.JSONDecodeError):
        broken_service.calculate(req)


# ---------------------------------------------------------------------------
# Monte Carlo Seed Zero & Determinism Tests (Finding C)
# ---------------------------------------------------------------------------


def test_monte_carlo_seed_zero_is_preserved_and_deterministic(service: RetirementService):
    req_seed_0 = RetirementPlanCreateRequest(
        title="Seed Zero Plan",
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
        monte_carlo_seed=0,  # Explicitly seed 0!
    )
    res_0_a = service.calculate(req_seed_0)
    res_0_b = service.calculate(req_seed_0)

    assert res_0_a.monte_carlo is not None
    assert res_0_b.monte_carlo is not None
    assert res_0_a.monte_carlo.seed == 0
    assert res_0_b.monte_carlo.seed == 0
    # Deterministic output with seed 0
    assert res_0_a.monte_carlo.mean_terminal_corpus == res_0_b.monte_carlo.mean_terminal_corpus
    assert res_0_a.monte_carlo.percentiles == res_0_b.monte_carlo.percentiles

    # Seed 0 output must differ from default seed 42
    req_seed_42 = RetirementPlanCreateRequest(
        title="Seed 42 Plan",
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
        monte_carlo_seed=42,
    )
    res_42 = service.calculate(req_seed_42)
    assert res_42.monte_carlo is not None
    assert res_42.monte_carlo.seed == 42
    # Verify different seeds yield different simulation sequences
    assert res_0_a.monte_carlo.mean_terminal_corpus != res_42.monte_carlo.mean_terminal_corpus


# ---------------------------------------------------------------------------
# Reference Dataset Parity Test
# ---------------------------------------------------------------------------


def test_reference_datasets_are_strictly_identical():
    backend_dir = Path(__file__).resolve().parents[2]
    repo_root = backend_dir.parent
    root_ref = repo_root / "data" / "reference" / "retirement_schemes.json"
    app_ref = backend_dir / "app" / "data" / "reference" / "retirement_schemes.json"
    assert root_ref.is_file(), f"Root reference file not found at {root_ref}"
    assert app_ref.is_file(), f"App reference file not found at {app_ref}"
    assert root_ref.read_bytes() == app_ref.read_bytes(), (
        "Root and app reference files must be strictly identical"
    )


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


# ---------------------------------------------------------------------------
# S4-LI01 PR #179 Review Findings Regression Tests
# ---------------------------------------------------------------------------


def test_monte_carlo_depletion_vs_loss_metric():
    """Verify that depletion probability reflects actual exhaustion rather than capital reduction.

    A portfolio that ends below starting corpus (S_T < S_0) but funds all withdrawals
    is a capital loss, NOT a depletion (ruin).
    """
    # Case 1: Large corpus funding modest living expenses.
    # Starting with 1 Cr (10,000,000), monthly expense 10,000 for 10 years (total 120 mo).
    # Expenses sum to ~1.2M. The portfolio easily sustains all withdrawals across all paths.
    # Depletion probability must be 0.0.
    mc_safe = RetirementService.simulate_retirement_monte_carlo(
        initial_corpus=10_000_000.0,
        monthly_expenses_at_retirement=10_000.0,
        annual_nominal_return=0.06,
        annual_volatility=0.10,
        annual_inflation=0.03,
        retirement_years=10,
        num_paths=500,
        seed=42,
    )
    assert mc_safe.probability_of_depletion == 0.0
    assert mc_safe.median_terminal_corpus > 0.0

    # Case 2: Inadequate corpus that exhausts early.
    # Starting with 100,000, monthly expense 50,000.
    # Depletes within 3 months across 100% of paths.
    mc_ruin = RetirementService.simulate_retirement_monte_carlo(
        initial_corpus=100_000.0,
        monthly_expenses_at_retirement=50_000.0,
        annual_nominal_return=0.06,
        annual_volatility=0.10,
        annual_inflation=0.03,
        retirement_years=5,
        num_paths=500,
        seed=42,
    )
    assert mc_ruin.probability_of_depletion == 1.0
    assert mc_ruin.mean_terminal_corpus == 0.0
    assert mc_ruin.median_terminal_corpus == 0.0
    assert all(v == 0.0 for v in mc_ruin.percentiles.values())


def test_monte_carlo_depletion_zero_volatility_matches_deterministic():
    """When volatility is 0, Monte Carlo depletion must match deterministic decumulation."""
    # Deterministic decumulation: 1,000,000 corpus, 15,000/mo expense, 6% return, 4% inflation, 10y
    is_exh, _, _, _ = RetirementService.simulate_decumulation_trajectory(
        initial_corpus=Decimal("1000000.00"),
        monthly_expenses_at_retirement=Decimal("15000.00"),
        annual_nominal_return_pct=Decimal("6.00"),
        annual_inflation_pct=Decimal("4.00"),
        retirement_years=10,
        start_age=60,
    )

    mc_zero_vol = RetirementService.simulate_retirement_monte_carlo(
        initial_corpus=1_000_000.0,
        monthly_expenses_at_retirement=15_000.0,
        annual_nominal_return=0.06,
        annual_volatility=0.0,
        annual_inflation=0.04,
        retirement_years=10,
        num_paths=200,
        seed=42,
    )
    expected_depletion = 1.0 if is_exh else 0.0
    assert mc_zero_vol.probability_of_depletion == expected_depletion

    # Under zero volatility, all percentiles must collapse to the exact same value
    p05 = mc_zero_vol.percentiles["p05"]
    p95 = mc_zero_vol.percentiles["p95"]
    assert abs(p05 - p95) < 1e-4


def test_zero_volatility_not_replaced_by_twelve_percent(service: RetirementService):
    """Input volatility 0.00% must be preserved as 0.0 and not replaced with default 12%."""
    req_zero_vol = RetirementPlanCreateRequest(
        title="Zero Volatility Plan",
        current_age=30,
        retirement_age=60,
        life_expectancy=85,
        current_corpus=Decimal("2000000.00"),
        monthly_contribution=Decimal("25000.00"),
        monthly_expenses=Decimal("20000.00"),
        expected_annual_return_pct=Decimal("10.00"),
        inflation_pct=Decimal("4.00"),
        withdrawal_rate_pct=Decimal("4.00"),
        run_monte_carlo=True,
        monte_carlo_volatility_pct=Decimal("0.00"),  # Explicit zero volatility!
        monte_carlo_seed=42,
    )
    res_zero = service.calculate(req_zero_vol)
    assert res_zero.monte_carlo is not None
    # All percentiles collapse to identical terminal value when volatility is 0
    p05 = res_zero.monte_carlo.percentiles["p05"]
    p50 = res_zero.monte_carlo.percentiles["p50"]
    p95 = res_zero.monte_carlo.percentiles["p95"]
    assert p50 > 0.0
    assert abs(p05 - p50) < 1e-3
    assert abs(p50 - p95) < 1e-3

    # Conversely, when volatility is None, default 12% applies and percentiles diverge
    req_default_vol = RetirementPlanCreateRequest(
        title="Default Volatility Plan",
        current_age=30,
        retirement_age=60,
        life_expectancy=85,
        current_corpus=Decimal("2000000.00"),
        monthly_contribution=Decimal("25000.00"),
        monthly_expenses=Decimal("20000.00"),
        expected_annual_return_pct=Decimal("10.00"),
        inflation_pct=Decimal("4.00"),
        withdrawal_rate_pct=Decimal("4.00"),
        run_monte_carlo=True,
        monte_carlo_volatility_pct=None,  # Should use default 12%
        monte_carlo_seed=42,
    )
    res_default = service.calculate(req_default_vol)
    assert res_default.monte_carlo is not None
    p05_def = res_default.monte_carlo.percentiles["p05"]
    p95_def = res_default.monte_carlo.percentiles["p95"]
    assert p95_def > p05_def  # Non-zero dispersion!


def test_rbi_inflation_target_resolves_renewed_and_historical_records(service: RetirementService):
    """Verify RBI inflation target resolves the 2026-2031 renewed record and historical record."""
    # Historical date: 2026-03-31 must resolve to 2021-2026 record (S.O. 1422(E))
    hist_params = service.list_scheme_parameters(as_of=date(2026, 3, 31))
    rbi_hist = next(p for p in hist_params if p.parameter_name == "rbi_cpi_inflation_target_pct")
    assert rbi_hist.effective_from == "2021-04-01"
    assert rbi_hist.effective_to == "2026-03-31"
    assert rbi_hist.value == Decimal("4.0")
    assert "1422(E)" in rbi_hist.source_name

    # Transition date: 2026-04-01 must resolve to 2026-2031 renewed record (S.O. 1580(E))
    trans_params = service.list_scheme_parameters(as_of=date(2026, 4, 1))
    rbi_trans = next(p for p in trans_params if p.parameter_name == "rbi_cpi_inflation_target_pct")
    assert rbi_trans.effective_from == "2026-04-01"
    assert rbi_trans.effective_to == "2031-03-31"
    assert rbi_trans.value == Decimal("4.0")
    assert "1580(E)" in rbi_trans.source_name

    # Current PR date: 2026-11-28 must resolve to renewed record
    curr_params = service.list_scheme_parameters(as_of=date(2026, 11, 28))
    rbi_curr = next(p for p in curr_params if p.parameter_name == "rbi_cpi_inflation_target_pct")
    assert rbi_curr.effective_from == "2026-04-01"
    assert rbi_curr.effective_to == "2031-03-31"
    assert rbi_curr.value == Decimal("4.0")
    assert "1580(E)" in rbi_curr.source_name

    # Horizon date: 2031-03-31 must resolve to renewed record
    end_params = service.list_scheme_parameters(as_of=date(2031, 3, 31))
    rbi_end = next(p for p in end_params if p.parameter_name == "rbi_cpi_inflation_target_pct")
    assert rbi_end.effective_from == "2026-04-01"
    assert rbi_end.effective_to == "2031-03-31"
    assert rbi_end.value == Decimal("4.0")


def test_accumulation_and_decumulation_effective_rate_consistency():
    """Verify accumulation and decumulation use consistent Effective Annual Rate conventions.

    At 12% effective annual return:
    - 1-year accumulation of 100,000 principal (PMT=0) yields exactly 112,000.00.
    - 1-year decumulation of 112,000 principal with 0 withdrawal yields exactly 112,000 * 1.12.
    - Monthly rate r_m = (1 + r)^(1/12) - 1 satisfies (1 + r_m)^12 = 1 + r.
    """
    principal = Decimal("100000.00")
    annual_return = Decimal("12.00")

    # Accumulation for 1 year
    accum = RetirementService.project_accumulation_corpus(
        current_corpus=principal,
        monthly_contribution=Decimal("0.00"),
        annual_return_pct=annual_return,
        years=1,
        effective_rate=True,
    )
    assert accum == Decimal("112000.00")

    # Decumulation for 1 year with 0 expenses
    _, _, _, trajectory = RetirementService.simulate_decumulation_trajectory(
        initial_corpus=accum,
        monthly_expenses_at_retirement=Decimal("0.00"),
        annual_nominal_return_pct=annual_return,
        annual_inflation_pct=Decimal("0.00"),
        retirement_years=1,
        start_age=60,
    )
    final_balance = trajectory[-1].ending_balance
    # 112,000 * 1.12 = 125,440.00
    assert final_balance == Decimal("125440.00")


@pytest.mark.parametrize(
    "scheme_id,eff_from,eff_to,expected_val,prev_val,next_val",
    [
        # EPF interest_rate_pct periods
        (
            "EPF",
            date(2021, 4, 1),
            date(2022, 3, 31),
            Decimal("8.10"),
            None,
            Decimal("8.15"),
        ),
        (
            "EPF",
            date(2022, 4, 1),
            date(2023, 3, 31),
            Decimal("8.15"),
            Decimal("8.10"),
            Decimal("8.25"),
        ),
        (
            "EPF",
            date(2023, 4, 1),
            date(2024, 3, 31),
            Decimal("8.25"),
            Decimal("8.15"),
            Decimal("8.25"),
        ),
        (
            "EPF",
            date(2024, 4, 1),
            date(2025, 3, 31),
            Decimal("8.25"),
            Decimal("8.25"),
            Decimal("8.25"),
        ),
        (
            "EPF",
            date(2025, 4, 1),
            date(2026, 3, 31),
            Decimal("8.25"),
            Decimal("8.25"),
            None,
        ),
        # PPF interest_rate_pct periods
        (
            "PPF",
            date(2019, 7, 1),
            date(2020, 3, 31),
            Decimal("7.9"),
            None,
            Decimal("7.1"),
        ),
        (
            "PPF",
            date(2020, 4, 1),
            date(2026, 9, 30),
            Decimal("7.1"),
            Decimal("7.9"),
            Decimal("7.1"),
        ),
        (
            "PPF",
            date(2026, 10, 1),
            date(2026, 12, 31),
            Decimal("7.1"),
            Decimal("7.1"),
            None,
        ),
        # SCSS interest_rate_pct periods
        (
            "SCSS",
            date(2023, 1, 1),
            date(2023, 12, 31),
            Decimal("8.0"),
            None,
            Decimal("8.2"),
        ),
        (
            "SCSS",
            date(2024, 1, 1),
            date(2026, 9, 30),
            Decimal("8.2"),
            Decimal("8.0"),
            Decimal("8.2"),
        ),
        (
            "SCSS",
            date(2026, 10, 1),
            date(2026, 12, 31),
            Decimal("8.2"),
            Decimal("8.2"),
            None,
        ),
    ],
)
def test_scheme_interest_rate_validity_windows_and_expiry(
    service: RetirementService,
    scheme_id: str,
    eff_from: date,
    eff_to: date,
    expected_val: Decimal,
    prev_val: Decimal | None,
    next_val: Decimal | None,
):
    """Verify every EPF, PPF, and SCSS interest rate window before, during, and after expiry."""
    from datetime import timedelta

    # 1. Date immediately before validity window
    before_date = eff_from - timedelta(days=1)
    if prev_val is None:
        with pytest.raises(ValueError, match="No effective parameter record found"):
            service.resolve_dated_parameter(scheme_id, "interest_rate_pct", as_of=before_date)
    else:
        prev_res = service.resolve_dated_parameter(
            scheme_id, "interest_rate_pct", as_of=before_date
        )
        assert prev_res.value == prev_val
        assert prev_res.effective_to == before_date.isoformat()

    # 2. First valid date
    first_res = service.resolve_dated_parameter(scheme_id, "interest_rate_pct", as_of=eff_from)
    assert first_res.value == expected_val
    assert first_res.effective_from == eff_from.isoformat()
    assert first_res.effective_to == eff_to.isoformat()

    # 3. Date within validity window (midpoint)
    mid_date = eff_from + (eff_to - eff_from) // 2
    mid_res = service.resolve_dated_parameter(scheme_id, "interest_rate_pct", as_of=mid_date)
    assert mid_res.value == expected_val
    assert mid_res.effective_from == eff_from.isoformat()
    assert mid_res.effective_to == eff_to.isoformat()

    # 4. Final valid date
    last_res = service.resolve_dated_parameter(scheme_id, "interest_rate_pct", as_of=eff_to)
    assert last_res.value == expected_val
    assert last_res.effective_from == eff_from.isoformat()
    assert last_res.effective_to == eff_to.isoformat()

    # 5. First date after expiry
    after_date = eff_to + timedelta(days=1)
    if next_val is None:
        with pytest.raises(ValueError, match="No effective parameter record found"):
            service.resolve_dated_parameter(scheme_id, "interest_rate_pct", as_of=after_date)
    else:
        next_res = service.resolve_dated_parameter(scheme_id, "interest_rate_pct", as_of=after_date)
        assert next_res.value == next_val
        assert next_res.effective_from == after_date.isoformat()


@pytest.mark.parametrize(
    "scheme_id,uncovered_date",
    [
        ("EPF", date(2026, 4, 1)),
        ("EPF", date(2026, 11, 28)),
        ("EPF", date(2030, 1, 1)),
        ("PPF", date(2027, 1, 1)),
        ("PPF", date(2030, 1, 1)),
        ("SCSS", date(2027, 1, 1)),
        ("SCSS", date(2030, 1, 1)),
    ],
)
def test_expired_scheme_rate_not_returned_for_uncovered_later_date(
    service: RetirementService,
    scheme_id: str,
    uncovered_date: date,
):
    """Expired EPF, PPF, and SCSS rates must never be returned for uncovered later dates."""
    with pytest.raises(ValueError, match="No effective parameter record found"):
        service.resolve_dated_parameter(scheme_id, "interest_rate_pct", as_of=uncovered_date)


def test_in_memory_repository_docstring_makes_no_thread_safe_claim():
    """InMemoryRetirementRepository must not claim thread safety without locking."""
    doc = (InMemoryRetirementRepository.__doc__ or "").lower()
    assert "not thread-safe" in doc or "thread-safe" not in doc
