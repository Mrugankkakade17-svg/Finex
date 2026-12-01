"""Schemas for Sprint 6: Grounded AI Learning Assistant, Feedback, and Smart Alert Rules."""

from typing import Any, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

IntentType = Literal[
    "CONCEPT_EDUCATION",
    "PORTFOLIO_EXPLANATION",
    "COMPARISON",
    "GENERAL_QUERY",
    "REFUSAL_UNSUPPORTED",
    "REFUSAL_FINANCIAL_ADVICE",
]


class Citation(BaseModel):
    chunk_id: str
    source_title: str
    section: str
    doc_date: str
    excerpt: str


class AIChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)
    conversation_id: Optional[str] = None
    portfolio_context_id: Optional[str] = None


class AIChatResponse(BaseModel):
    conversation_id: str
    message_id: str
    intent: IntentType
    answer_text: str
    citations: List[Citation] = Field(default_factory=list)
    limitations_disclaimer: str
    model_version: str = "finex-grounded-rag-v1"
    prompt_version: str = "prompts/ai_assistant_v1.md"
    safe_fallback_used: bool = False


class AIFeedbackRequest(BaseModel):
    message_id: str
    rating: Literal["THUMBS_UP", "THUMBS_DOWN"]
    comment: Optional[str] = Field(default=None, max_length=500)


class AlertRuleCreate(BaseModel):
    rule_name: str = Field(..., min_length=2, max_length=80)
    condition_type: Literal[
        "PRICE_THRESHOLD", "PCT_CHANGE", "CONCENTRATION_LIMIT", "GOAL_OFF_TRACK"
    ]
    target_symbol_or_goal: str = Field(..., min_length=1, max_length=40)
    comparison_operator: Literal["GT", "LT", "GTE", "LTE", "EQ"]
    threshold_value: float = Field(
        ...,
        description=(
            "Comparison threshold value. For CONCENTRATION_LIMIT (portfolio drift) and "
            "PCT_CHANGE rules, values represent percentage points (e.g., 5.0 for 5% drift "
            "or price change). For PRICE_THRESHOLD, values represent native currency units."
        ),
    )
    cooldown_minutes: int = Field(default=60, ge=5, le=1440)


class AlertRulePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule_name: Optional[str] = Field(default=None, min_length=2, max_length=80)
    condition_type: Optional[
        Literal["PRICE_THRESHOLD", "PCT_CHANGE", "CONCENTRATION_LIMIT", "GOAL_OFF_TRACK"]
    ] = None
    target_symbol_or_goal: Optional[str] = Field(default=None, min_length=1, max_length=40)
    comparison_operator: Optional[Literal["GT", "LT", "GTE", "LTE", "EQ"]] = None
    threshold_value: Optional[float] = None
    cooldown_minutes: Optional[int] = Field(default=None, ge=5, le=1440)
    is_active: Optional[bool] = None

    @model_validator(mode="before")
    @classmethod
    def validate_patch(cls, values: object) -> object:
        if not isinstance(values, dict):
            return values
        if not values:
            raise ValueError("At least one alert rule field must be provided")
        if any(value is None for value in values.values()):
            raise ValueError("Alert rule fields cannot be null")
        return values


class NotificationPreferencesPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    in_app_enabled: Optional[bool] = None
    push_enabled: Optional[bool] = None
    email_enabled: Optional[bool] = None

    @model_validator(mode="before")
    @classmethod
    def validate_patch(cls, values: object) -> object:
        if not isinstance(values, dict):
            return values
        if not values:
            raise ValueError("At least one notification preference must be provided")
        if any(value is None for value in values.values()):
            raise ValueError("Notification preferences cannot be null")
        return values


class NotificationPreferences(BaseModel):
    in_app_enabled: bool = True
    push_enabled: bool = False
    email_enabled: bool = False
    updated_at: str


class AlertEvent(BaseModel):
    event_id: str
    rule_id: str
    dedupe_key: str
    event_type: Literal["price", "drift", "goal", "streak"]
    payload: dict[str, Any]
    created_at: str


class AlertRule(BaseModel):
    rule_id: str
    rule_name: str
    condition_type: str
    target_symbol_or_goal: str
    comparison_operator: str
    threshold_value: float = Field(
        ...,
        description=(
            "Comparison threshold value. For CONCENTRATION_LIMIT and PCT_CHANGE rules, "
            "values represent percentage points (e.g., 5.0 for 5%)."
        ),
    )
    cooldown_minutes: int
    is_active: bool = True
    created_at: str


class NotificationItem(BaseModel):
    notification_id: str
    rule_id: Optional[str]
    title: str
    body: str
    severity: Literal["INFO", "WARNING", "CRITICAL"]
    created_at: str
    is_read: bool = False
