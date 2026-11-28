"""FinEx AI Simulation Package.

This package contains analytical simulation and stress-testing engines,
including historical stress scenarios, drawdown analysis, and seeded Monte Carlo models.
"""

from __future__ import annotations

from ai.simulation.monte_carlo import (
    DISCLAIMER_TEXT,
    DOCUMENTED_ASSUMPTIONS,
    DOCUMENTED_LIMITATIONS,
    MAX_SIMULATION_ELEMENTS,
    CompoundingConvention,
    InvalidSimulationInputError,
    MonteCarloConfig,
    MonteCarloEngine,
    MonteCarloError,
    MonteCarloResult,
    NumericalInstabilityError,
    run_monte_carlo,
    theoretical_gbm_expected,
    theoretical_gbm_terminal,
    theoretical_gbm_variance,
)
from ai.simulation.stress import (
    HISTORICAL_SCENARIOS,
    DrawdownPoint,
    DuplicateObservationError,
    HistoricalStressEngine,
    InsufficientDataError,
    InvalidObservationError,
    PriceObservation,
    ScenarioWindow,
    ScenarioWindowError,
    StressEngineError,
    StressScenarioResult,
    calculate_drawdown_series,
    calculate_stress_metrics,
    evaluate_from_candles,
    evaluate_scenario_window,
    normalize_observations,
)

__all__ = [
    # Monte Carlo simulation exports
    "DISCLAIMER_TEXT",
    "DOCUMENTED_ASSUMPTIONS",
    "DOCUMENTED_LIMITATIONS",
    "MAX_SIMULATION_ELEMENTS",
    "CompoundingConvention",
    "InvalidSimulationInputError",
    "MonteCarloConfig",
    "MonteCarloEngine",
    "MonteCarloError",
    "MonteCarloResult",
    "NumericalInstabilityError",
    "run_monte_carlo",
    "theoretical_gbm_expected",
    "theoretical_gbm_terminal",
    "theoretical_gbm_variance",
    # Historical stress & drawdown exports
    "HISTORICAL_SCENARIOS",
    "DrawdownPoint",
    "DuplicateObservationError",
    "HistoricalStressEngine",
    "InsufficientDataError",
    "InvalidObservationError",
    "PriceObservation",
    "ScenarioWindow",
    "ScenarioWindowError",
    "StressEngineError",
    "StressScenarioResult",
    "calculate_drawdown_series",
    "calculate_stress_metrics",
    "evaluate_from_candles",
    "evaluate_scenario_window",
    "normalize_observations",
]
