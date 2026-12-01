"""Authoritative Retirement Planning and Quantitative Calculation Service (S4-LI01).

Implements:
1. Deterministic accumulation corpus projection with monthly compounding (annuity-due)
2. Fisher equation inflation and exact real return conversion
3. Inflation-adjusted retirement expense and withdrawal modeling
4. Safe withdrawal rate (SWR) and exact depletion-based required corpus
5. Month-by-month decumulation trajectory with exact exhaustion detection
6. Age-based and risk-based glidepath asset allocation integrating S3-LI01
7. Date-aware regulatory parameter resolution with interval and overlap validation
8. Seeded S4-MI01 Monte Carlo stochastic trajectory integration (preserving seed 0)
9. High-precision Decimal arithmetic with CENT rounding and educational boundaries
"""

from __future__ import annotations

import json
import math
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple
from uuid import uuid4

import numpy as np
from ai.simulation.monte_carlo import (
    PERCENTILE_KEYS,
    PERCENTILE_LEVELS,
)

from app.repositories.retirement_repository import retirement_repository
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
    """Locate the canonical retirement schemes reference dataset."""
    candidates = [
        Path(__file__).resolve().parents[1] / "data" / "reference" / "retirement_schemes.json",
        Path.cwd() / "data" / "reference" / "retirement_schemes.json",
        Path.cwd().parent / "data" / "reference" / "retirement_schemes.json",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0]


class InMemoryRetirementRepository:
    """In-memory, owner-scoped repository for tests and ephemeral single-threaded use.

    Not thread-safe; callers requiring concurrent access or durable persistence
    must use RetirementRepository.
    """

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
        self.repository = repository or retirement_repository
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
                data = json.load(f)
            if not isinstance(data, dict) or "schemes" not in data:
                raise ValueError(
                    f"Invalid reference dataset schema at {self._reference_path}: "
                    "top-level object must contain 'schemes' list."
                )
            self._schemes_cache = data
        return self._schemes_cache

    @staticmethod
    def _validate_parameter_intervals(
        scheme_id: str,
        parameter_name: str,
        parameters: List[Dict[str, Any]],
    ) -> None:
        """Validate date interval consistency and reject overlapping windows."""
        matching = [p for p in parameters if p.get("parameter_name") == parameter_name]
        for i, p1 in enumerate(matching):
            f1 = p1.get("effective_from")
            t1 = p1.get("effective_to")
            if not f1 or not isinstance(f1, str):
                raise ValueError(
                    f"Parameter '{parameter_name}' in scheme '{scheme_id}' has missing "
                    "or invalid 'effective_from'."
                )
            if t1 is not None:
                if not isinstance(t1, str):
                    raise ValueError(
                        f"Parameter '{parameter_name}' in scheme '{scheme_id}' has invalid "
                        "'effective_to'."
                    )
                if f1 > t1:
                    raise ValueError(
                        f"Invalid effective date range: effective_from '{f1}' is after "
                        f"effective_to '{t1}' for parameter '{parameter_name}' "
                        f"in scheme '{scheme_id}'."
                    )
            # Compare with other records for the same parameter
            for j in range(i + 1, len(matching)):
                p2 = matching[j]
                f2 = p2.get("effective_from")
                t2 = p2.get("effective_to")
                # Interval overlap test: max(f1, f2) <= min(t1, t2)
                start = max(f1, str(f2))
                end = min(t1 or "9999-12-31", t2 or "9999-12-31")
                if start <= end:
                    raise ValueError(
                        "Overlapping or duplicate effective date windows detected for parameter "
                        f"'{parameter_name}' in scheme '{scheme_id}': "
                        f"[{f1}, {t1}] and [{f2}, {t2}]."
                    )

    def resolve_dated_parameter(
        self,
        scheme_id: str,
        parameter_name: str,
        as_of: Optional[date] = None,
    ) -> DatedParameterInfo:
        """Resolve a scheme parameter effective as of a specific date with provenance.

        Deterministic date matching:
        - Rejects overlapping date records for the same scheme and parameter.
        - Validates effective dates and interval consistency.
        - Exactly one record must match: effective_from <= as_of <= effective_to.
        """
        data = self._load_reference_data()
        as_of_date = as_of or date.today()
        as_of_str = as_of_date.isoformat()

        scheme = next((s for s in data.get("schemes", []) if s.get("scheme_id") == scheme_id), None)
        if not scheme:
            raise ValueError(f"Unknown retirement scheme '{scheme_id}'.")

        # Validate intervals and reject overlapping records
        self._validate_parameter_intervals(scheme_id, parameter_name, scheme.get("parameters", []))

        matching: List[Dict[str, Any]] = []
        for param in scheme.get("parameters", []):
            if param.get("parameter_name") != parameter_name:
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
        if len(matching) > 1:
            raise ValueError(
                f"Ambiguous parameter records: multiple overlapping records ({len(matching)}) "
                f"match as_of date {as_of_str} for parameter '{parameter_name}' "
                f"in scheme '{scheme_id}'."
            )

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
        """List all active parameters for one or all schemes as of the requested date.

        Performs interval validation to ensure no ambiguous or overlapping records exist.
        """
        data = self._load_reference_data()
        as_of_date = as_of or date.today()
        as_of_str = as_of_date.isoformat()

        results: List[DatedParameterInfo] = []
        for scheme in data.get("schemes", []):
            if scheme_id and scheme.get("scheme_id") != scheme_id:
                continue
            s_id = scheme["scheme_id"]
            parameters = scheme.get("parameters", [])

            # Group parameters by name and validate intervals
            param_names = {p["parameter_name"] for p in parameters if "parameter_name" in p}
            for p_name in param_names:
                self._validate_parameter_intervals(s_id, p_name, parameters)

            matched_for_scheme: Dict[str, Dict[str, Any]] = {}
            for param in parameters:
                p_name = param["parameter_name"]
                eff_from = param["effective_from"]
                eff_to = param.get("effective_to")
                if eff_from <= as_of_str and (eff_to is None or as_of_str <= eff_to):
                    if p_name in matched_for_scheme:
                        raise ValueError(
                            f"Ambiguous parameter records: multiple records match as_of date "
                            f"{as_of_str} for parameter '{p_name}' in scheme '{s_id}'."
                        )
                    matched_for_scheme[p_name] = param

            for p_name, chosen in matched_for_scheme.items():
                results.append(
                    DatedParameterInfo(
                        scheme_id=s_id,
                        parameter_name=p_name,
                        value=Decimal(str(chosen["value"])),
                        unit=chosen["unit"],
                        category=chosen["category"],
                        effective_from=chosen["effective_from"],
                        effective_to=chosen.get("effective_to"),
                        source_name=chosen["source_name"],
                        source_url=chosen["source_url"],
                        notes=chosen.get("notes"),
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
        """Compute the exact annualized real return using the non-linear Fisher equation.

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
        effective_rate: bool = True,
    ) -> Decimal:
        """Compute accumulated wealth at retirement with monthly compounding and contributions.

        Cash-flow timing:
            Contributions occur at the beginning of each monthly period (annuity-due compounding).

        Rate conventions:
            - Default (effective_rate=True): Effective annual rate converted to monthly rate:
              r_m = (1 + annual_return_pct / 100)^(1/12) - 1
            - Nominal APR (effective_rate=False): Nominal APR compounded monthly:
              r_m = (annual_return_pct / 100) / 12

        Compound interest formula:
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
            rate_dec = annual_return_pct / HUNDRED
            if effective_rate:
                if rate_dec <= -ONE:
                    raise ValueError("Annual return cannot be -100% or below.")
                monthly_rate = ((ONE + rate_dec) ** (ONE / TWELVE)) - ONE
            else:
                monthly_rate = rate_dec / TWELVE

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
        """Simulate month-by-month decumulation with exact exhaustion boundary detection.

        Expenses increase monthly by monthly inflation: (1 + i)^(1/12) - 1.
        Remaining balance compounds monthly: (1 + r_nom)^(1/12) - 1.

        Boundary semantics:
        - If initial_corpus <= 0, immediate exhaustion occurs at month 1.
        - If balance is smaller than monthly withdrawal, partial withdrawal exhausts at month m.
        - If balance exactly covers withdrawal leaving 0 balance, exhaustion is reported at month m.
        - Never reports an extra month of available funds after depletion.
        - Returns: (is_exhausted, exhaustion_age, exhaustion_month, monthly_trajectory)
        """
        with localcontext() as ctx:
            ctx.prec = 34
            r_m = ((ONE + (annual_nominal_return_pct / HUNDRED)) ** (ONE / TWELVE)) - ONE
            i_m = ((ONE + (annual_inflation_pct / HUNDRED)) ** (ONE / TWELVE)) - ONE

            balance = initial_corpus
            monthly_withdrawal = monthly_expenses_at_retirement
            trajectory: List[MonthlyCashflowEntry] = []
            total_months = retirement_years * 12

            # Boundary: initial corpus is zero or non-positive
            if balance <= ZERO:
                trajectory.append(
                    MonthlyCashflowEntry(
                        month=1,
                        age=start_age,
                        starting_balance=ZERO,
                        contribution_or_withdrawal=ZERO,
                        investment_growth=ZERO,
                        ending_balance=ZERO,
                        phase="RETIREMENT",
                    )
                )
                return True, start_age, 1, trajectory

            for m in range(1, total_months + 1):
                current_age = start_age + ((m - 1) // 12)
                start_bal = balance

                # Case A: starting balance cannot cover full monthly withdrawal
                if start_bal < monthly_withdrawal:
                    actual_withdrawal = start_bal
                    trajectory.append(
                        MonthlyCashflowEntry(
                            month=m,
                            age=current_age,
                            starting_balance=start_bal.quantize(CENT, rounding=ROUND_HALF_UP),
                            contribution_or_withdrawal=-actual_withdrawal.quantize(
                                CENT, rounding=ROUND_HALF_UP
                            ),
                            investment_growth=ZERO,
                            ending_balance=ZERO,
                            phase="RETIREMENT",
                        )
                    )
                    return True, current_age, m, trajectory

                # Case B: starting balance covers monthly withdrawal
                after_withdrawal = start_bal - monthly_withdrawal
                growth = (after_withdrawal * r_m).quantize(CENT, rounding=ROUND_HALF_UP)
                end_bal = (after_withdrawal + growth).quantize(CENT, rounding=ROUND_HALF_UP)

                # Check if this period exactly exhausted the remaining capital
                if end_bal <= ZERO:
                    end_bal = ZERO
                    trajectory.append(
                        MonthlyCashflowEntry(
                            month=m,
                            age=current_age,
                            starting_balance=start_bal.quantize(CENT, rounding=ROUND_HALF_UP),
                            contribution_or_withdrawal=-monthly_withdrawal.quantize(
                                CENT, rounding=ROUND_HALF_UP
                            ),
                            investment_growth=growth,
                            ending_balance=ZERO,
                            phase="RETIREMENT",
                        )
                    )
                    return True, current_age, m, trajectory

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

            return False, None, None, trajectory

    # -----------------------------------------------------------------------
    # Stochastic Monte Carlo Retirement Decumulation Simulation
    # -----------------------------------------------------------------------

    @staticmethod
    def simulate_retirement_monte_carlo(
        initial_corpus: float,
        monthly_expenses_at_retirement: float,
        annual_nominal_return: float,
        annual_volatility: float,
        annual_inflation: float,
        retirement_years: int,
        num_paths: int = 1000,
        seed: int = 42,
    ) -> RetirementSimulationSummary:
        """Simulate month-by-month stochastic retirement decumulation and depletion probability.

        Financial and Stochastic Model:
        - Simulates portfolio paths starting at initial_corpus over retirement_years.
        - At each monthly step, expenses are withdrawn at beginning-of-period (annuity-due).
        - Withdrawals escalate monthly by inflation: (1 + annual_inflation)^(1/12) - 1.
        - Remaining balance after withdrawal compounds by Geometric Brownian Motion (GBM):
          If volatility > 0:
            growth = exp((mu_cont - 0.5 * sigma^2) * dt + sigma * sqrt(dt) * Z)
          If volatility == 0:
            growth = exp(mu_cont * dt) = (1 + annual_nominal_return)^(1/12)
        - True Depletion Condition:
          A path is marked depleted if at any month its balance is insufficient to fund
          the full required monthly withdrawal or hits 0. Depleted paths remain at 0 balance.
        - probability_of_depletion: Proportion of simulated paths that experience depletion.
        - Deterministic reproducibility is strictly guaranteed via isolated numpy PRNG seed.
        """
        if retirement_years <= 0:
            raise ValueError("Retirement years must be strictly positive.")
        if num_paths <= 0:
            raise ValueError("Number of paths must be strictly positive.")

        total_months = retirement_years * 12
        dt = 1.0 / 12.0

        # Compounding convention: Effective Annual Rate (EAR)
        if annual_nominal_return <= -1.0:
            raise ValueError("Annual nominal return cannot be -100% or below.")
        mu_continuous = math.log(1.0 + annual_nominal_return)

        if annual_inflation <= -1.0:
            raise ValueError("Annual inflation cannot be -100% or below.")
        i_m = ((1.0 + annual_inflation) ** (1.0 / 12.0)) - 1.0

        sigma = max(0.0, float(annual_volatility))

        disclaimer = (
            "For educational and illustrative purposes only. Stochastic Monte Carlo simulations "
            "model lognormal portfolio dispersion and retirement withdrawal depletion under "
            "constant volatility and drift assumptions, without performance guarantees."
        )

        # Boundary: initial corpus <= 0 immediately depletes
        if initial_corpus <= 0.0:
            zero_percentiles = {k: 0.0 for k in PERCENTILE_KEYS}
            return RetirementSimulationSummary(
                initial_corpus=float(initial_corpus),
                time_horizon_years=float(retirement_years),
                num_paths=num_paths,
                seed=seed,
                mean_terminal_corpus=0.0,
                median_terminal_corpus=0.0,
                probability_of_depletion=1.0,
                percentiles=zero_percentiles,
                disclaimer=disclaimer,
            )

        rng = np.random.default_rng(seed)

        balances = np.full(num_paths, float(initial_corpus), dtype=np.float64)
        is_depleted = np.zeros(num_paths, dtype=bool)

        monthly_withdrawal = float(monthly_expenses_at_retirement)

        drift_step = (mu_continuous - 0.5 * (sigma**2)) * dt
        diffusion_step = sigma * math.sqrt(dt)
        growth_factor_zero_vol = math.exp(mu_continuous * dt)

        for _ in range(1, total_months + 1):
            active_mask = ~is_depleted
            if not np.any(active_mask):
                break

            # 1. Check if starting balance can fund full monthly withdrawal
            cant_fund = active_mask & (balances < monthly_withdrawal)
            if np.any(cant_fund):
                is_depleted[cant_fund] = True
                balances[cant_fund] = 0.0

            active_mask = ~is_depleted
            if not np.any(active_mask):
                break

            # 2. Deduct beginning-of-period withdrawal (annuity-due)
            remaining = balances[active_mask] - monthly_withdrawal

            # 3. Check if deduction leaves zero or negative balance
            zero_remaining = remaining <= 0.0
            if np.any(zero_remaining):
                active_indices = np.where(active_mask)[0]
                depleted_indices = active_indices[zero_remaining]
                is_depleted[depleted_indices] = True
                balances[depleted_indices] = 0.0

            # 4. Apply investment growth to surviving positive balances
            surviving_mask = ~is_depleted
            if np.any(surviving_mask):
                surviving_remaining = balances[surviving_mask] - monthly_withdrawal
                if sigma == 0.0:
                    balances[surviving_mask] = surviving_remaining * growth_factor_zero_vol
                else:
                    num_surviving = int(np.sum(surviving_mask))
                    z_shocks = rng.standard_normal(size=num_surviving, dtype=np.float64)
                    step_growth = np.exp(drift_step + diffusion_step * z_shocks)
                    balances[surviving_mask] = surviving_remaining * step_growth

            # 5. Escalate living expenses by monthly inflation for next month
            monthly_withdrawal *= 1.0 + i_m

        # Final statistics
        prob_depletion = float(np.mean(is_depleted))
        mean_terminal = float(np.mean(balances))
        median_terminal = float(np.median(balances))

        percentile_values = np.percentile(balances, PERCENTILE_LEVELS)
        percentiles_dict: Dict[str, float] = {
            k: float(v) for k, v in zip(PERCENTILE_KEYS, percentile_values)
        }

        return RetirementSimulationSummary(
            initial_corpus=float(initial_corpus),
            time_horizon_years=float(retirement_years),
            num_paths=num_paths,
            seed=seed,
            mean_terminal_corpus=mean_terminal,
            median_terminal_corpus=median_terminal,
            probability_of_depletion=prob_depletion,
            percentiles=percentiles_dict,
            disclaimer=disclaimer,
        )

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

        Asset weight invariants:
        - sum(weights) == 1.0000 at every step.
        - Equity tapers linearly from age 35 to retirement age down to the conservative floor (20%).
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

        # 2. Accumulated corpus (consistent Effective Annual Rate convention)
        projected_corpus = self.project_accumulation_corpus(
            current_corpus=inputs.current_corpus,
            monthly_contribution=inputs.monthly_contribution,
            annual_return_pct=inputs.expected_annual_return_pct,
            years=years,
            effective_rate=True,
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

        # 8. Dated Scheme Parameters (unmasked exceptions so missing/corrupt data raises explicitly)
        as_of = inputs.as_of_date or date.today()
        dated_params: List[DatedParameterInfo] = self.list_scheme_parameters(as_of=as_of)

        # 9. Monte Carlo Stochastic Simulation (S4-MI01 / S4-LI01)
        mc_summary: Optional[RetirementSimulationSummary] = None
        if inputs.run_monte_carlo and projected_corpus > ZERO:
            annual_ret_float = float(inputs.expected_annual_return_pct / HUNDRED)
            effective_vol = (
                Decimal("12.00")
                if inputs.monte_carlo_volatility_pct is None
                else inputs.monte_carlo_volatility_pct
            )
            vol_float = float(effective_vol / HUNDRED)
            effective_seed = 42 if inputs.monte_carlo_seed is None else inputs.monte_carlo_seed
            mc_summary = self.simulate_retirement_monte_carlo(
                initial_corpus=float(projected_corpus),
                monthly_expenses_at_retirement=float(monthly_exp_ret),
                annual_nominal_return=annual_ret_float,
                annual_volatility=vol_float,
                annual_inflation=float(inputs.inflation_pct / HUNDRED),
                retirement_years=retirement_years,
                num_paths=1000,
                seed=effective_seed,
            )

        assumptions = [
            (
                "Monthly contributions are invested at the beginning of each monthly period "
                "(annuity-due)."
            ),
            (
                f"Nominal investment return is assumed at {inputs.expected_annual_return_pct}% "
                "p.a. effective rate compounded monthly (r_m = (1 + r)^(1/12) - 1)."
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
