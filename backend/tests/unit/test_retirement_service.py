from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.repositories.retirement_repository import RetirementRepository
from app.schemas.retirement import RetirementPlanCreateRequest
from app.services.retirement_service import RetirementService


def request(**overrides):
    values = {
        "title": "My retirement",
        "current_age": 35,
        "retirement_age": 65,
        "life_expectancy": 90,
        "current_corpus": "100000",
        "monthly_contribution": "1000",
        "monthly_expenses": "3000",
        "expected_annual_return_pct": "6",
        "inflation_pct": "3",
        "withdrawal_rate_pct": "4",
    }
    return RetirementPlanCreateRequest(**(values | overrides))


def test_retirement_projection_is_deterministic_and_inflates_expenses():
    inputs = request()
    first = RetirementService.calculate(inputs)
    second = RetirementService.calculate(inputs)

    assert first == second
    assert first.years_to_retirement == 30
    assert first.retirement_years == 25
    assert first.projected_corpus > inputs.current_corpus
    assert first.monthly_expenses_at_retirement > inputs.monthly_expenses
    assert first.required_corpus == first.annual_expenses_at_retirement / Decimal("0.04")


@pytest.mark.parametrize(
    "overrides",
    [
        {"title": "   "},
        {"retirement_age": 35},
        {"life_expectancy": 65},
        {"monthly_expenses": "NaN"},
        {"monthly_expenses": "0.001"},
        {"monthly_expenses": "0.005"},
        {"current_corpus": "100.001"},
        {"expected_annual_return_pct": "31"},
    ],
)
def test_invalid_retirement_inputs_are_rejected(overrides):
    with pytest.raises(ValidationError):
        request(**overrides)


def test_repository_persists_and_isolates_users(tmp_path):
    repository = RetirementRepository(tmp_path / "retirement.sqlite3")
    service = RetirementService(repository)
    plan = service.create("user-a", request())

    assert repository.get("user-a", plan.plan_id) == plan
    assert repository.list("user-a") == [plan]
    assert repository.get("user-b", plan.plan_id) is None
    assert repository.list("user-b") == []
    assert repository.delete("user-b", plan.plan_id) is False
    assert repository.delete("user-a", plan.plan_id) is True
