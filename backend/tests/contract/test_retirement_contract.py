"""Contract and schema serialization tests for FinEx Retirement models (S4-LI01)."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.retirement import (
    RetirementCalculation,
    RetirementPlanCreateRequest,
    RetirementPlanResponse,
    utc_now,
)


def test_retirement_plan_create_request_schema_contract():
    schema = RetirementPlanCreateRequest.model_json_schema()
    assert "properties" in schema
    assert "current_age" in schema["properties"]
    assert "retirement_age" in schema["properties"]
    assert "current_corpus" in schema["properties"]
    assert "monthly_contribution" in schema["properties"]
    assert "monthly_expenses" in schema["properties"]
    assert "withdrawal_rate_pct" in schema["properties"]
    assert "risk_category" in schema["properties"]


def test_retirement_plan_extra_fields_forbidden():
    payload = {
        "title": "Contract Plan",
        "current_age": 30,
        "retirement_age": 60,
        "life_expectancy": 85,
        "current_corpus": "50000.00",
        "monthly_contribution": "500.00",
        "monthly_expenses": "2000.00",
        "expected_annual_return_pct": "8.00",
        "inflation_pct": "4.00",
        "unauthorized_field": "injected",
    }
    with pytest.raises(ValidationError):
        RetirementPlanCreateRequest(**payload)


def test_retirement_plan_response_serialization_round_trip():
    req = RetirementPlanCreateRequest(
        title="Serialized Plan",
        current_age=30,
        retirement_age=60,
        life_expectancy=85,
        current_corpus=Decimal("50000.00"),
        monthly_contribution=Decimal("500.00"),
        monthly_expenses=Decimal("2000.00"),
        expected_annual_return_pct=Decimal("8.00"),
        inflation_pct=Decimal("4.00"),
    )
    calc = RetirementCalculation(
        years_to_retirement=30,
        retirement_years=25,
        projected_corpus=Decimal("1200000.00"),
        monthly_expenses_at_retirement=Decimal("6486.80"),
        annual_expenses_at_retirement=Decimal("77841.60"),
        required_corpus=Decimal("1946040.00"),
        funded_ratio_pct=Decimal("61.66"),
        assumptions=["Test assumption"],
    )
    plan = RetirementPlanResponse(
        plan_id="ret-test-123",
        title="Serialized Plan",
        inputs=req,
        calculation=calc,
        created_at=utc_now(),
    )

    json_str = plan.model_dump_json()
    assert "ret-test-123" in json_str

    deserialized = RetirementPlanResponse.model_validate_json(json_str)
    assert deserialized.plan_id == plan.plan_id
    assert deserialized.calculation.projected_corpus == calc.projected_corpus
