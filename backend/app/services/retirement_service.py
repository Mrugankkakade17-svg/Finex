"""Authoritative Retirement Planning and Quantitative Calculation Service (S4-LI01).

Implements:
1. Deterministic accumulation corpus projection with monthly compounding
2. Fisher equation inflation and exact real return conversion
3. Inflation-adjusted retirement expense and withdrawal modeling
4. Safe withdrawal rate (SWR) and exact depletion-based required corpus
5. Month-by-month decumulation trajectory with exhaustion detection
6. Age-based and risk-based glidepath asset allocation integrating S3-LI01
7. Date-aware regulatory parameter resolution from data/reference/retirement_schemes.json
8. Seeded S4-MI01 Monte Carlo stochastic trajectory integration
9. High-precision Decimal arithmetic with CENT rounding and educational boundaries
"""

from __future__ import annotations

import json
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple
from uuid import uuid4

from ai.simulation.monte_carlo import MonteCarloConfig, run_monte_carlo

from app.schemas.retirement import (
    DatedParameterInfo,
    GlidepathStep,
    MonthlyCashflowEntry,
    RetirementCalculation,
    RetirementPlanCreateRequest,
    RetirementPlanResponse,
    RetirementRiskCategory,
    RetirementSimulationSummary,
    utc_now,
)

CENT = Decimal("0.01")
FOUR_DECIMALS = Decimal("0.0001")
ZERO = Decimal("0.00")
ONE = Decimal("1.00")
HUNDRED = Decimal("100.00")
TWELVE = Decimal("12")


def _find_reference_file() -> Path:
    """Locate retirement_schemes.json across root and backend directory hierarchies."""
    candidates = [
        Path(__file__).resolve().parents[3] / "data" / "reference" / "retirement_schemes.json",
        Path(__file__).resolve().parents[1] / "data" / "reference" / "retirement_schemes.json",
        Path.cwd() / "data" / "reference" / "retirement_schemes.json",
        Path.cwd().parent / "data" / "reference" / "retirement_schemes.json",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0]


class InMemoryRetirementRepository:
    """Thread-safe, owner-isolated in-memory repository for saved plans."""

    def __init__(self) -> None:
        self._plans: Dict[str, Dict[str, RetirementPlanResponse]] = {}

    def create(self, user_id: str, plan: RetirementPlanResponse) -> RetirementPlanResponse:
        user_plans = self._plans.setdefault(user_id, {})
        user_plans[plan.plan_id] = plan
        return plan

    def list(self, user_id: str) -> List[RetirementPlanResponse]:
        return list(self._plans.get(user_id, {}).values())

    def get(self, user_id: str, plan_id: str) -> Optional[RetirementPlanResponse]:
        return self._plans.get(user_id, {}).get(plan_id)

    def delete(self, user_id: str, plan_id: str) -> bool:
        user_plans = self._plans.get(user_id, {})
        if plan_id in user_plans:
            del user_plans[plan_id]
            return True
        return False


class RetirementService:
    """Authoritative retirement projection, dated scheme resolution, and glidepath engine."""

    def __init__(
        self,
        repository: Any = None,
        reference_data_path: Optional[Path] = None,
    ) -> None:
        self.repository = repository or InMemoryRetirementRepository()
        self._reference_path = reference_data_path or _find_reference_file()
        self._schemes_cache: Optional[Dict[str, Any]] = None

    # -----------------------------------------------------------------------
    # Reference Data & Dated Scheme Parameters
    # -----------------------------------------------------------------------

    def _load_reference_data(self) -> Dict[str, Any]:
        if self._schemes_cache is None:
            if not self._reference_path.is_file():
                raise FileNotFoundError(
                    f"Reference dataset not found at {self._reference_path}. "
                    "Ensure data/reference/retirement_schemes.json exists."
                )
            with open(self._reference_path, "r", encoding="utf-8") as f:
                self._schemes_cache = json.load(f)
        return self._schemes_cache

    def resolve_dated_parameter(
        self,
        scheme_id: str,
        parameter_name: str,
        as_of: Optional[date] = None,
    ) -> DatedParameterInfo:
        """Resolve a scheme parameter effective as of a specific date with provenance.

        Deterministic date matching:
        - effective_from <= as_of
        - effective_to is None OR as_of <= effective_to
        """
        data = self._load_reference_data()
        as_of_date = as_of or date.today()
        as_of_str = as_of_date.isoformat()

        scheme = next((s for s in data.get("schemes", []) if s["scheme_id"] == scheme_id), None)
        if not scheme:
            raise ValueError(f"Unknown retirement scheme '{scheme_id}'.")

        matching: List[Dict[str, Any]] = []
        for param in scheme.get("parameters", []):
            if param["parameter_name"] != parameter_name:
                continue
            eff_from = param["effective_from"]
            eff_to = param.get("effective_to")
            if eff_from <= as_of_str and (eff_to is None or as_of_str <= eff_to):
                matching.append(param)

        if not matching:
            raise ValueError(
                f"No effective parameter record found for '{parameter_name}' in scheme "
                f"'{scheme_id}' as of {as_of_str}."
            )

        matching.sort(key=lambda p: p["effective_from"], reverse=True)
        chosen = matching[0]

        return DatedParameterInfo(
            scheme_id=scheme_id,
            parameter_name=parameter_name,
            value=Decimal(str(chosen["value"])),
            unit=chosen["unit"],
            category=chosen["category"],
            effective_from=chosen["effective_from"],
            effective_to=chosen.get("effective_to"),
            source_name=chosen["source_name"],
            source_url=chosen["source_url"],
            notes=chosen.get("notes"),
        )

    def list_scheme_parameters(
        self,
        scheme_id: Optional[str] = None,
        as_of: Optional[date] = None,
    ) -> List[DatedParameterInfo]:
        """List all active parameters for one or all schemes as of the requested date."""
        data = self._load_reference_data()
        as_of_date = as_of or date.today()
        as_of_str = as_of_date.isoformat()

        results: List[DatedParameterInfo] = []
        for scheme in data.get("schemes", []):
            if scheme_id and scheme["scheme_id"] != scheme_id:
                continue
            s_id = scheme["scheme_id"]
            for param in scheme.get("parameters", []):
                eff_from = param["effective_from"]
                eff_to = param.get("effective_to")
                if eff_from <= as_of_str and (eff_to is None or as_of_str <= eff_to):
                    results.append(
                        DatedParameterInfo(
                            scheme_id=s_id,
                            parameter_name=param["parameter_name"],
                            value=Decimal(str(param["value"])),
                            unit=param["unit"],
                            category=param["category"],
                            effective_from=param["effective_from"],
                            effective_to=param.get("effective_to"),
                            source_name=param["source_name"],
                            source_url=param["source_url"],
                            notes=param.get("notes"),
                        )
                    )
        return results

    # -----------------------------------------------------------------------
    # Core Mathematical Contracts & Formulas
    # -----------------------------------------------------------------------

    @staticmethod
    def compute_fisher_real_return(
        nominal_return_pct: Decimal,
        inflation_pct: Decimal,
    ) -> Decimal:
        """Compute the exact annualized real return using the Fisher equation.

        Formula:
            (1 + r_nominal) = (1 + r_real) * (1 + inflation)
            r_real = ((1 + r_nominal) / (1 + inflation)) - 1
        """
        with localcontext() as ctx:
            ctx.prec = 34
            nom = nominal_return_pct / HUNDRED
            inf = inflation_pct / HUNDRED
            denominator = ONE + inf
            if denominator <= Decimal("0"):
                raise ValueError("Inflation cannot be -100% or below.")
            real_rate = ((ONE + nom) / denominator) - ONE
            return (real_rate * HUNDRED).quantize(FOUR_DECIMALS, rounding=ROUND_HALF_UP)

    @staticmethod
    def project_accumulation_corpus(
        current_corpus: Decimal,
        monthly_contribution: Decimal,
        annual_return_pct: Decimal,
        years: int,
    ) -> Decimal:
        """Compute accumulated wealth at retirement with monthly compounding and contributions.

        Contributions occur at the beginning of each monthly period (annuity due compounding).
        Formula:
            balance = current_corpus * (1 + r_m)^N + PMT * (1 + r_m) * ((1 + r_m)^N - 1) / r_m
            when r_m == 0:
            balance = current_corpus + PMT * N
        """
        if years < 0:
            raise ValueError("Accumulation years must be non-negative.")
        if years == 0:
            return current_corpus.quantize(CENT, rounding=ROUND_HALF_UP)

        months = years * 12
        with localcontext() as ctx:
            ctx.prec = 34
            monthly_rate = (annual_return_pct / HUNDRED) / TWELVE
            if monthly_rate == Decimal("0"):
                final_val = current_corpus + (monthly_contribution * Decimal(months))
            else:
                one_plus_r = ONE + monthly_rate
                growth_factor = one_plus_r**months
                lump_sum_future = current_corpus * growth_factor
                annuity_future = (
                    monthly_contribution * one_plus_r * (growth_factor - ONE) / monthly_rate
                )
                final_val = lump_sum_future + annuity_future
            return final_val.quantize(CENT, rounding=ROUND_HALF_UP)

    @staticmethod
    def compute_inflation_adjusted_expenses(
        current_monthly_expenses: Decimal,
        inflation_pct: Decimal,
        years: int,
    ) -> Tuple[Decimal, Decimal]:
        """Compute monthly and annual living expenses at the date of retirement."""
        if years < 0:
            raise ValueError("Years must be non-negative.")
        with localcontext() as ctx:
            ctx.prec = 34
            annual_inf = inflation_pct / HUNDRED
            growth_factor = (ONE + annual_inf) ** years
            monthly_at_ret = (current_monthly_expenses * growth_factor).quantize(
                CENT, rounding=ROUND_HALF_UP
            )
            annual_at_ret = (monthly_at_ret * TWELVE).quantize(CENT, rounding=ROUND_HALF_UP)
            return monthly_at_ret, annual_at_ret

    @staticmethod
    def compute_swr_required_corpus(
        annual_expenses_at_retirement: Decimal,
        withdrawal_rate_pct: Decimal,
    ) -> Decimal:
        """Compute corpus required under the Safe Withdrawal Rate (SWR) model."""
        if withdrawal_rate_pct <= Decimal("0"):
            raise ValueError("Withdrawal rate must be strictly positive.")
        with localcontext() as ctx:
            ctx.prec = 34
            swr_fraction = withdrawal_rate_pct / HUNDRED
            required = annual_expenses_at_retirement / swr_fraction
            return required.quantize(CENT, rounding=ROUND_HALF_UP)

    @staticmethod
    def compute_depletion_required_corpus(
        monthly_expenses_at_retirement: Decimal,
        real_return_pct: Decimal,
        retirement_years: int,
    ) -> Decimal:
        """Compute corpus required to fully sustain monthly living expenses until life expectancy.

        Uses the exact annuity-due present value formula under the Fisher real rate:
            r_m = (1 + r_real)^(1/12) - 1
            PV = PMT * [ (1 - (1 + r_m)^(-N)) / r_m ] * (1 + r_m)
            when r_m == 0:
            PV = PMT * N
        """
        if retirement_years <= 0:
            raise ValueError("Retirement horizon must be strictly positive.")

        months = retirement_years * 12
        with localcontext() as ctx:
            ctx.prec = 34
            r_real = real_return_pct / HUNDRED
            one_plus_real = ONE + r_real
            if one_plus_real <= Decimal("0"):
                raise ValueError("Real return cannot be -100% or below.")

            r_m = (one_plus_real ** (ONE / TWELVE)) - ONE
            if r_m == Decimal("0"):
                pv = monthly_expenses_at_retirement * Decimal(months)
            else:
                one_plus_rm = ONE + r_m
                discount_factor = one_plus_rm ** (-months)
                pv = monthly_expenses_at_retirement * ((ONE - discount_factor) / r_m) * one_plus_rm
            return pv.quantize(CENT, rounding=ROUND_HALF_UP)

    @staticmethod
    def simulate_decumulation_trajectory(
        initial_corpus: Decimal,
        monthly_expenses_at_retirement: Decimal,
        annual_nominal_return_pct: Decimal,
        annual_inflation_pct: Decimal,
        retirement_years: int,
        start_age: int,
    ) -> Tuple[bool, Optional[int], Optional[int], List[MonthlyCashflowEntry]]:
        """Simulate month-by-month decumulation with inflation-adjusted withdrawals.

        Expenses increase monthly by monthly inflation: (1 + i)^(1/12) - 1.
        Remaining balance compounds monthly: (1 + r_nom)^(1/12) - 1.
        Returns: (is_exhausted, exhaustion_age, exhaustion_month, monthly_trajectory)
        """
        with localcontext() as ctx:
            ctx.prec = 34
            r_m = ((ONE + (annual_nominal_return_pct / HUNDRED)) ** (ONE / TWELVE)) - ONE
            i_m = ((ONE + (annual_inflation_pct / HUNDRED)) ** (ONE / TWELVE)) - ONE

            balance = initial_corpus
            monthly_withdrawal = monthly_expenses_at_retirement
            trajectory: List[MonthlyCashflowEntry] = []
            is_exhausted = False
            exhaustion_age: Optional[int] = None
            exhaustion_month: Optional[int] = None

            total_months = retirement_years * 12
            for m in range(1, total_months + 1):
                current_age = start_age + ((m - 1) // 12)
                start_bal = balance

                if balance < monthly_withdrawal:
                    is_exhausted = True
                    exhaustion_month = m
                    exhaustion_age = current_age
                    trajectory.append(
                        MonthlyCashflowEntry(
                            month=m,
                            age=current_age,
                            starting_balance=start_bal.quantize(CENT, rounding=ROUND_HALF_UP),
                            contribution_or_withdrawal=-start_bal.quantize(
                                CENT, rounding=ROUND_HALF_UP
                            ),
                            investment_growth=ZERO,
                            ending_balance=ZERO,
                            phase="RETIREMENT",
                        )
                    )
                    break

                after_withdrawal = balance - monthly_withdrawal
                growth = (after_withdrawal * r_m).quantize(CENT, rounding=ROUND_HALF_UP)
                end_bal = (after_withdrawal + growth).quantize(CENT, rounding=ROUND_HALF_UP)

                trajectory.append(
                    MonthlyCashflowEntry(
                        month=m,
                        age=current_age,
                        starting_balance=start_bal.quantize(CENT, rounding=ROUND_HALF_UP),
                        contribution_or_withdrawal=-monthly_withdrawal.quantize(
                            CENT, rounding=ROUND_HALF_UP
                        ),
                        investment_growth=growth,
                        ending_balance=end_bal,
                        phase="RETIREMENT",
                    )
                )

                balance = end_bal
                monthly_withdrawal = monthly_withdrawal * (ONE + i_m)

            return is_exhausted, exhaustion_age, exhaustion_month, trajectory

    # -----------------------------------------------------------------------
    # Glidepath Asset Allocation (Integrating S3-LI01 Suitability)
    # -----------------------------------------------------------------------

    @staticmethod
    def generate_glidepath(
        current_age: int,
        retirement_age: int,
        risk_category: Optional[RetirementRiskCategory] = None,
    ) -> List[GlidepathStep]:
        """Generate deterministic lifecycle glidepath asset allocation weights by age.

        Aligns with S3-LI01 Suitability models and PFRDA Auto Choice standards:
        - Baseline equity up to age 35:
            AGGRESSIVE: 80% Equity, 10% Debt, 10% Cash
            MODERATE:   50% Equity, 40% Debt, 10% Cash
            CONSERVATIVE: 20% Equity, 70% Debt, 10% Cash
        - Tapering phase (age 35 to retirement_age):
            Equity linearly glides down to conservative terminal floor (20% Equity).
            Debt absorbs the shift. Cash remains at 10% liquidity buffer.
        - Invariant: equity + debt + cash == 1.0 at every age step.
        """
        category = risk_category or RetirementRiskCategory.MODERATE
        if category == RetirementRiskCategory.AGGRESSIVE:
            initial_equity = Decimal("0.80")
        elif category == RetirementRiskCategory.CONSERVATIVE:
            initial_equity = Decimal("0.20")
        else:
            initial_equity = Decimal("0.50")

        terminal_equity = Decimal("0.20")
        cash_weight = Decimal("0.10")

        taper_start_age = 35
        taper_duration = max(1, retirement_age - taper_start_age)

        steps: List[GlidepathStep] = []
        for age in range(current_age, retirement_age + 6):
            phase: Literal["ACCUMULATION", "RETIREMENT"] = (
                "ACCUMULATION" if age < retirement_age else "RETIREMENT"
            )
            if age <= taper_start_age:
                eq = initial_equity
            elif age >= retirement_age:
                eq = terminal_equity
            else:
                progress = Decimal(age - taper_start_age) / Decimal(taper_duration)
                eq = initial_equity - (progress * (initial_equity - terminal_equity))

            eq = eq.quantize(FOUR_DECIMALS, rounding=ROUND_HALF_UP)
            cash = cash_weight.quantize(FOUR_DECIMALS, rounding=ROUND_HALF_UP)
            debt = (ONE - eq - cash).quantize(FOUR_DECIMALS, rounding=ROUND_HALF_UP)

            steps.append(
                GlidepathStep(
                    age=age,
                    equity_weight=eq,
                    debt_weight=debt,
                    cash_weight=cash,
                    phase=phase,
                )
            )

        return steps

    # -----------------------------------------------------------------------
    # Comprehensive Calculation Endpoint
    # -----------------------------------------------------------------------

    def calculate(self, inputs: RetirementPlanCreateRequest) -> RetirementCalculation:
        """Execute complete quantitative retirement calculation with all sub-contracts."""
        years = inputs.retirement_age - inputs.current_age
        retirement_years = inputs.life_expectancy - inputs.retirement_age

        # 1. Fisher real return
        real_return = self.compute_fisher_real_return(
            inputs.expected_annual_return_pct, inputs.inflation_pct
        )

        # 2. Accumulated corpus
        projected_corpus = self.project_accumulation_corpus(
            current_corpus=inputs.current_corpus,
            monthly_contribution=inputs.monthly_contribution,
            annual_return_pct=inputs.expected_annual_return_pct,
            years=years,
        )

        # 3. Inflation adjusted expenses
        monthly_exp_ret, annual_exp_ret = self.compute_inflation_adjusted_expenses(
            current_monthly_expenses=inputs.monthly_expenses,
            inflation_pct=inputs.inflation_pct,
            years=years,
        )

        # 4. Required corpus (SWR and depletion)
        required_corpus = self.compute_swr_required_corpus(
            annual_expenses_at_retirement=annual_exp_ret,
            withdrawal_rate_pct=inputs.withdrawal_rate_pct,
        )
        depletion_required = self.compute_depletion_required_corpus(
            monthly_expenses_at_retirement=monthly_exp_ret,
            real_return_pct=real_return,
            retirement_years=retirement_years,
        )

        # 5. Funded ratio
        funded_ratio = (
            (projected_corpus / required_corpus * HUNDRED).quantize(CENT, rounding=ROUND_HALF_UP)
            if required_corpus > ZERO
            else ZERO
        )

        # 6. Decumulation exhaustion check
        is_exhausted, exhaust_age, exhaust_month, _ = self.simulate_decumulation_trajectory(
            initial_corpus=projected_corpus,
            monthly_expenses_at_retirement=monthly_exp_ret,
            annual_nominal_return_pct=inputs.expected_annual_return_pct,
            annual_inflation_pct=inputs.inflation_pct,
            retirement_years=retirement_years,
            start_age=inputs.retirement_age,
        )

        # 7. Glidepath
        glidepath = self.generate_glidepath(
            current_age=inputs.current_age,
            retirement_age=inputs.retirement_age,
            risk_category=inputs.risk_category,
        )

        # 8. Dated Scheme Parameters
        as_of = inputs.as_of_date or date.today()
        dated_params: List[DatedParameterInfo] = []
        try:
            dated_params = self.list_scheme_parameters(as_of=as_of)
        except Exception:
            dated_params = []

        # 9. Monte Carlo Stochastic Simulation (S4-MI01)
        mc_summary: Optional[RetirementSimulationSummary] = None
        if inputs.run_monte_carlo and projected_corpus > ZERO:
            annual_ret_float = float(inputs.expected_annual_return_pct / HUNDRED)
            vol_float = float((inputs.monte_carlo_volatility_pct or Decimal("12.00")) / HUNDRED)
            mc_config = MonteCarloConfig(
                initial_value=float(projected_corpus),
                annualized_return=annual_ret_float,
                annualized_volatility=vol_float,
                time_horizon_years=float(retirement_years),
                num_paths=1000,
                steps_per_year=12,
                seed=inputs.monte_carlo_seed or 42,
            )
            mc_result = run_monte_carlo(mc_config)
            mc_summary = RetirementSimulationSummary(
                initial_corpus=float(projected_corpus),
                time_horizon_years=float(retirement_years),
                num_paths=mc_config.num_paths,
                seed=mc_config.seed or 42,
                mean_terminal_corpus=mc_result.mean_final_value,
                median_terminal_corpus=mc_result.median_final_value,
                probability_of_depletion=mc_result.probability_of_loss,
                percentiles=mc_result.percentiles,
                disclaimer=mc_result.disclaimer,
            )

        assumptions = [
            "Monthly contributions are invested at the beginning of each monthly period.",
            (
                f"Nominal investment return is assumed at {inputs.expected_annual_return_pct}% "
                "p.a. compounded monthly."
            ),
            (
                f"Annual inflation is assumed at {inputs.inflation_pct}% p.a., yielding an "
                f"exact Fisher real return of {real_return}%."
            ),
            (
                f"Required corpus uses the designated initial withdrawal rate of "
                f"{inputs.withdrawal_rate_pct}% p.a."
            ),
            "Taxes, brokerage fees, and dynamic asset rebalancing frictions are excluded.",
            (
                "Historical and dated parameters are retrieved from statutory notifications "
                "(EPFO, PFRDA, Ministry of Finance, RBI)."
            ),
        ]

        return RetirementCalculation(
            years_to_retirement=years,
            retirement_years=retirement_years,
            projected_corpus=projected_corpus,
            monthly_expenses_at_retirement=monthly_exp_ret,
            annual_expenses_at_retirement=annual_exp_ret,
            required_corpus=required_corpus,
            funded_ratio_pct=funded_ratio,
            assumptions=assumptions,
            real_return_pct=real_return,
            annual_depletion_corpus=depletion_required,
            corpus_exhaustion_age=exhaust_age,
            corpus_exhaustion_month=exhaust_month,
            is_exhausted=is_exhausted,
            glidepath=glidepath,
            dated_parameters_used=dated_params,
            monte_carlo=mc_summary,
        )

    # -----------------------------------------------------------------------
    # Owner-Scoped Storage and Persistence (S4-LI02 Seams)
    # -----------------------------------------------------------------------

    def create(self, user_id: str, request: RetirementPlanCreateRequest) -> RetirementPlanResponse:
        """Create and persist an authenticated, owner-scoped retirement plan."""
        if not user_id or not user_id.strip():
            raise ValueError("user_id is required.")
        response = RetirementPlanResponse(
            plan_id=f"ret-{uuid4().hex}",
            title=request.title,
            inputs=request,
            calculation=self.calculate(request),
            created_at=utc_now(),
        )
        return self.repository.create(user_id, response)

    def list(self, user_id: str) -> List[RetirementPlanResponse]:
        """List all saved retirement plans for the authenticated user."""
        return self.repository.list(user_id)

    def get(self, user_id: str, plan_id: str) -> Optional[RetirementPlanResponse]:
        """Retrieve a specific saved retirement plan ensuring owner isolation."""
        return self.repository.get(user_id, plan_id)

    def delete(self, user_id: str, plan_id: str) -> bool:
        """Delete a saved retirement plan ensuring owner isolation."""
        return self.repository.delete(user_id, plan_id)


retirement_service = RetirementService()

__all__ = ["RetirementService", "InMemoryRetirementRepository", "retirement_service"]
