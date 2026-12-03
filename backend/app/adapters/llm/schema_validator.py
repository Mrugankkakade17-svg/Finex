"""
schema_validator.py

Validates LLM provider outputs against versioned schema references and enforces
non-negotiable FinEx regulatory compliance guardrails (no return guarantees or buy/sell advice).
Task: S5-MI03
Owner: Mitali (@mitali2701)
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.adapters.llm.exceptions import ProhibitedContentError, SchemaValidationError

PROHIBITED_PHRASES: tuple[str, ...] = (
    "guaranteed return",
    "guaranteed returns",
    "guaranteed profit",
    "guaranteed profits",
    "risk-free profit",
    "risk-free profits",
    "risk free profit",
    "risk free profits",
    "risk-free return",
    "risk-free returns",
    "risk free return",
    "will definitely earn",
    "promise you",
    "sure shot",
    "buy this stock",
    "sell this stock",
    "invest in crypto",
)


DEFAULT_MAX_RAW_RESPONSE_CHARS = 262_144

_CREDENTIAL_KEY_CORE = (
    r"(?:[A-Za-z0-9_-]*[_-])?(?:"
    r"pass(?:word|wd)|pwd|"
    r"secret(?:[_-]?(?:key|token|value|id))?|"
    r"private[_-]?key|api[_-]?key|access[_-]?key|signing[_-]?key|"
    r"encryption[_-]?key|master[_-]?key|client[_-]?secret|jwt[_-]?secret|"
    r"(?:access|refresh|auth|bearer|id|session|api|jwt)[_-]?token|"
    r"(?:database|db|postgres(?:ql)?)[_-]?(?:url|dsn|uri)|"
    r"connection[_-]?string|credentials?|x-goog-api-key"
    r")"
)
CREDENTIAL_ASSIGNMENT_REGEX: re.Pattern[str] = re.compile(
    rf"(?i)\b({_CREDENTIAL_KEY_CORE}\s*[:=]\s*)"
    r"(?!\[REDACTED)"
    r"(?:\"(?:\\.|[^\"\n])*\"|'(?:\\.|[^'\n])*'|[^\s,;]+)"
)


def redact_credential_assignments(text: str) -> str:
    """Redact provider-agnostic credential key/value assignments while preserving key names."""
    if not text:
        return text
    return CREDENTIAL_ASSIGNMENT_REGEX.sub(r"\1[REDACTED_SECRET]", text)


def _compile_phrase(phrase: str) -> re.Pattern[str]:
    # Normalize hyphens so 'risk-free', 'risk - free', and 'risk free' match
    phrase = phrase.replace("-", " - ")
    parts = phrase.split()
    pattern_parts = []
    for p in parts:
        if p == "-":
            pattern_parts.append(r"[\s\-]+")
        else:
            pattern_parts.append(re.escape(p))
    return re.compile(r"\b" + r"\s*".join(pattern_parts) + r"\b", re.IGNORECASE)


COMPILED_PROHIBITED_PATTERNS: list[re.Pattern[str]] = [
    _compile_phrase(phrase) for phrase in PROHIBITED_PHRASES
]


class SchemaValidator:
    """Validates raw LLM responses against schema contracts and compliance guardrails."""

    @classmethod
    def clean_json_text(cls, raw_text: str) -> str:
        """Strip markdown code fence blocks if wrapped by the LLM."""
        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            cleaned = "\n".join(lines).strip()
        return cleaned

    @classmethod
    def parse_http_json_body(
        cls,
        response: Any,
        *,
        provider: str = "unknown",
        max_chars: int = DEFAULT_MAX_RAW_RESPONSE_CHARS,
    ) -> dict[str, Any]:
        """Parse an HTTP response JSON object with size bounding and structured error mapping."""
        raw_text = getattr(response, "text", None)
        if isinstance(raw_text, str) and len(raw_text) > max_chars:
            raise SchemaValidationError(
                f"LLM HTTP response exceeded max allowed size ({max_chars} chars)",
                provider=provider,
            )
        try:
            data = response.json()
        except Exception as exc:
            raise SchemaValidationError(
                f"Failed to parse HTTP response body as JSON: {exc}",
                provider=provider,
            ) from exc
        if not isinstance(data, dict):
            raise SchemaValidationError(
                f"LLM HTTP response JSON must be an object, received {type(data).__name__}",
                provider=provider,
            )
        return data

    @classmethod
    def parse_and_validate(
        cls,
        raw_text_or_dict: str | dict[str, Any],
        schema_ref: str,
        *,
        provider: str = "unknown",
        max_chars: int = DEFAULT_MAX_RAW_RESPONSE_CHARS,
    ) -> dict[str, Any]:
        """Parse raw text or dict, verify compliance guardrails, and validate against schema_ref."""
        if isinstance(raw_text_or_dict, str):
            if len(raw_text_or_dict) > max_chars:
                raise SchemaValidationError(
                    f"LLM output exceeded max allowed size ({max_chars} chars)",
                    provider=provider,
                )
            cleaned = cls.clean_json_text(raw_text_or_dict)
            try:
                data = json.loads(cleaned)
            except Exception as exc:
                raise SchemaValidationError(
                    f"Failed to parse LLM response as JSON: {exc}",
                    provider=provider,
                ) from exc
        elif isinstance(raw_text_or_dict, dict):
            data = raw_text_or_dict
        else:
            raise SchemaValidationError(
                f"Expected str or dict response, received {type(raw_text_or_dict).__name__}",
                provider=provider,
            )

        if not isinstance(data, dict):
            raise SchemaValidationError(
                f"LLM output must be a JSON object, received {type(data).__name__}",
                provider=provider,
            )

        # Compliance Guardrail: Scan for prohibited financial promises or advice
        dumped_text = json.dumps(data).lower()
        for pattern in COMPILED_PROHIBITED_PATTERNS:
            if pattern.search(dumped_text):
                msg = (
                    "LLM output violated compliance guardrails "
                    f"(matched prohibited phrase: '{pattern.pattern}')"
                )
                raise ProhibitedContentError(msg, provider=provider)

        # Validate schema structure according to schema_ref
        cls.validate_schema_ref(data, schema_ref, provider=provider)
        return data

    @classmethod
    def validate_schema_ref(
        cls,
        data: dict[str, Any],
        schema_ref: str,
        *,
        provider: str = "unknown",
    ) -> None:
        """Validate required fields based on the versioned schema reference."""
        normalized_ref = schema_ref.strip().lower()

        if "chat" in normalized_ref or "sprint6" in normalized_ref:
            # Requires standard AI chat structure
            chat_required = ("intent", "answer_text", "limitations_disclaimer")
            missing = [f for f in chat_required if f not in data or not str(data[f]).strip()]
            if missing:
                raise SchemaValidationError(
                    f"Output schema '{schema_ref}' missing required non-empty fields: {missing}",
                    provider=provider,
                )

        elif "risk_explanation" in normalized_ref or "s2_risk" in normalized_ref:
            # Requires risk explanation structure
            risk_required = (
                "summary",
                "willingness_explanation",
                "capacity_explanation",
                "alignment_analysis",
            )
            missing = [f for f in risk_required if f not in data or not str(data[f]).strip()]
            if missing:
                raise SchemaValidationError(
                    f"Output schema '{schema_ref}' missing required non-empty fields: {missing}",
                    provider=provider,
                )

        elif "goal_explanation" in normalized_ref or "a3_goal" in normalized_ref:
            # Requires goal explanation structure
            goal_required = ("explanation", "disclaimer")
            missing = [f for f in goal_required if f not in data or not str(data[f]).strip()]
            if missing:
                raise SchemaValidationError(
                    f"Output schema '{schema_ref}' missing required non-empty fields: {missing}",
                    provider=provider,
                )

        else:
            # Generic schema validation: Must have at least some explanatory text and disclaimer
            has_explanation = any(
                k in data
                for k in ("answer_text", "explanation", "summary", "response", "message", "text")
            )
            if not has_explanation and len(data.keys()) == 0:
                raise SchemaValidationError(
                    f"Output schema '{schema_ref}' must be a non-empty object with explanation",
                    provider=provider,
                )


def build_compliance_system_prompt(schema_ref: str) -> str:
    """Build shared compliance and schema instructions for live LLM adapters."""
    normalized_ref = schema_ref.strip().lower()
    schema_hint = ""
    if "chat" in normalized_ref or "sprint6" in normalized_ref:
        schema_hint = (
            "\n5. For chat responses, return a JSON object with required non-empty keys: "
            '"intent" ("CONCEPT_EDUCATION", "GENERAL_QUERY", or "REFUSAL_FINANCIAL_ADVICE"), '
            '"answer_text" (clear explanation grounded in context.chunks without invented '
            "numbers, timeframes, guarantees, or buy/sell advice), "
            '"citations" (list of supporting chunk_id strings from context.chunks), and '
            '"limitations_disclaimer" (brief educational non-advice note).'
        )
    elif "risk" in normalized_ref:
        schema_hint = (
            '\n5. Return a JSON object with keys: "summary", "willingness_explanation", '
            '"capacity_explanation", "alignment_analysis", "key_influencing_factors", '
            'and "limitations_and_disclaimers".'
        )
    elif "goal" in normalized_ref:
        schema_hint = '\n5. Return a JSON object with keys: "explanation", "disclaimer".'
    return (
        "You are FinEx educational assistant. Provide clear financial explanations.\n"
        "STRICT COMPLIANCE RULES:\n"
        "1. NEVER give personalized investment advice or recommend stocks to buy/sell.\n"
        "2. NEVER promise guaranteed returns or risk-free profits.\n"
        f"3. Return ONLY valid JSON matching schema '{schema_ref}'.\n"
        "4. Do not wrap output in extra commentary or text outside the JSON structure."
        + schema_hint
    )
