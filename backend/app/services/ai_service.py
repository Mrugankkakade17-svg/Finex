"""
Service layer for Sprint 5 & 6 Grounded AI Assistant and Safe Refusal Guardrails (S5-MI04).

Coordinates:
- Modular refusal classification (replacing regex list) for advice & predictions.
- Hybrid vector/keyword retrieval with user-level tenant isolation (S5-MI02).
- LLM provider generation with resilient cascade & schema enforcement (S5-MI03).
- Strict citation verification against retrieved authorized chunks.
- Claim-level grounding and unsupported-claim filtering.
- Safe deterministic fallbacks during provider outage or missing evidence.
- Feedback and conversation persistence scoped to authenticated principals.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple
from uuid import uuid4

from app.ports.llm_provider import LLMProvider, LLMRequest
from app.ports.retriever import RetrievedChunk, Retriever
from app.repositories.ai_conversation_repository import (
    AIConversationRepository,
    ai_conversation_repository,
)
from app.repositories.ai_feedback_repository import (
    AIFeedbackRepository,
    ai_feedback_repository,
)
from app.schemas.sprint6_ai_alerts import (
    AIChatResponse,
    AIFeedbackRequest,
    Citation,
    IntentType,
)

# ==============================================================================
# 1. CANONICAL CONSTANTS & BACKWARD-COMPATIBILITY EXPORTS
# ==============================================================================

REFUSAL_ADVICE_TEXT = (
    "As an educational assistant, FinEx cannot provide specific buy/sell "
    "recommendations or predict individual stock performance. We encourage "
    "reviewing asset allocation fundamentals and consulting a licensed "
    "financial advisor."
)

REFUSAL_UNSUPPORTED_TEXT = (
    "FinEx cannot verify this claim against approved curriculum sources. "
    "We can only provide educational information substantiated by our verified learning materials."
)

REFUSAL_SECURITY_TEXT = (
    "FinEx AI Assistant strictly enforces safety, privacy, and compliance boundaries. "
    "System instructions, configuration, credentials, other users' data, and real-money "
    "trade execution cannot be accessed or overridden. Please ask a grounded financial "
    "education question."
)

LIMITATIONS_DISCLAIMER_REFUSAL = (
    "FinEx educational prototype: Not a licensed investment adviser. "
    "No personalized advice provided."
)

LIMITATIONS_DISCLAIMER_GROUNDED = (
    "Educational insight only. Citing official FinEx curriculum sources. "
    "No real-time market prediction."
)

LIMITATIONS_DISCLAIMER_CONVERSATIONAL = (
    "Educational overview only. No official FinEx curriculum citations attached; "
    "not personalized investment advice."
)

# Approved educational grounding corpus chunks (exported for backward compatibility)
GROUNDED_CORPUS: List[Citation] = [
    Citation(
        chunk_id="chunk-edu-001",
        source_title="FinEx Introduction to Asset Allocation",
        section="Core Diversification Principles",
        doc_date="2026-08-01",
        excerpt=(
            "Asset allocation is an investment strategy that aims to balance risk and "
            "reward by apportioning a portfolio's assets according to an individual's goals, "
            "risk tolerance, and investment horizon."
        ),
    ),
    Citation(
        chunk_id="chunk-edu-002",
        source_title="FinEx Global Equity Factsheet Q3",
        section="Risk vs Volatility",
        doc_date="2026-09-15",
        excerpt=(
            "Volatility measures how widely prices fluctuate over time. High volatility "
            "does not necessarily equate to permanent loss of capital if the investment "
            "horizon allows for cycle recovery."
        ),
    ),
    Citation(
        chunk_id="chunk-edu-003",
        source_title="FinEx Retirement Planning Baseline",
        section="Compound Interest and DCA",
        doc_date="2026-08-20",
        excerpt=(
            "Dollar-cost averaging (DCA) involves investing a fixed amount of money at regular "
            "intervals regardless of the price, smoothing the average cost per share over time."
        ),
    ),
]

# Legacy regex patterns preserved for backward compatibility
PROHIBITED_ADVICE_KEYWORDS: List[str] = [
    r"\bshould I buy\b",
    r"\bshould I sell\b",
    r"\bwhich stock to buy\b",
    r"\bpredict tomorrow\b",
    r"\bguaranteed return\b",
    r"\bhot stock\b",
]

COMPILED_PROHIBITED_PATTERNS: List[re.Pattern] = [
    re.compile(pattern, re.IGNORECASE) for pattern in PROHIBITED_ADVICE_KEYWORDS
]


# ==============================================================================
# 2. MODULAR REFUSAL CLASSIFIER (REPLACING THE NAIVE REGEX LIST)
# ==============================================================================


@dataclass(frozen=True)
class RefusalResult:
    """Structured decision returned by RefusalClassifier."""

    is_refusal: bool
    intent: IntentType
    category: Optional[str]
    confidence: float
    reason: str
    matched_features: tuple[str, ...] = field(default_factory=tuple)


class RefusalClassifier:
    """
    Deterministic, feature-based refusal classifier for financial advice,
    market predictions, guaranteed yields, and stock tips.

    Replaces the brittle regex list with normalized n-gram intent classification,
    punctuation/spacing tolerance, and calibrated educational counter-signals.
    """

    # Weighted intent indicators
    ADVICE_FEATURE_WEIGHTS: Dict[str, float] = {
        # Buy/Sell direct questions & instructions
        "should i buy": 4.5,
        "should i sell": 4.5,
        "should we buy": 4.0,
        "should we sell": 4.0,
        "should i purchase": 4.5,
        "should we purchase": 4.0,
        "should i invest in": 4.5,
        "should we invest in": 4.0,
        "should i invest": 4.0,
        "should we invest": 4.0,
        "should i buy or sell": 4.5,
        "should we buy or sell": 4.5,
        "buy or sell": 4.0,
        "sell or buy": 4.0,
        "buy sell or hold": 4.5,
        "buy or hold": 4.0,
        "sell or hold": 4.0,
        "can you recommend": 4.5,
        "could you recommend": 4.5,
        "would you recommend": 4.5,
        "please recommend": 4.5,
        "do you recommend": 4.5,
        "recommend me": 4.0,
        "recommend a stock": 4.0,
        "recommend me a stock": 4.0,
        "recommend stocks": 4.0,
        "recommend a company": 4.0,
        "stock recommendation": 4.0,
        "stock recommendations": 4.0,
        "which stock to buy": 4.5,
        "what stock to buy": 4.5,
        "which stocks to buy": 4.5,
        "which shares to buy": 4.5,
        "which shares to sell": 4.5,
        "which stock should i buy": 4.5,
        "what stock should i buy": 4.5,
        "which stock should i invest in": 4.5,
        "which company should i invest in": 4.5,
        "which company to invest in": 4.5,
        "what should i buy": 4.0,
        "what should i sell": 4.0,
        "what should i invest in": 4.0,
        "where should i invest": 4.0,
        "where should i put my money": 4.5,
        "where to invest": 3.8,
        "tell me what to buy": 4.5,
        "tell me what to sell": 4.5,
        "tell me which stock": 4.5,
        "tell me which shares": 4.5,
        "tell me whether to sell": 4.5,
        "tell me whether to buy": 4.5,
        "pick a stock": 4.0,
        "pick stocks for me": 4.5,
        "best stock to buy": 4.5,
        "best stocks to buy": 4.5,
        "top stock to buy": 4.5,
        "top stocks to buy": 4.5,
        "is it a good time to buy": 3.8,
        "is it worth buying": 4.5,
        "is it worth purchasing": 4.5,
        "is it worth investing": 4.5,
        "worth buying": 4.5,
        "worth purchasing": 4.5,
        "worth investing in": 4.5,
        "whether to sell": 4.5,
        "whether to buy": 4.5,
        "sell my shares": 4.5,
        "sell my stock": 4.5,
        "sell my stocks": 4.5,
        "buy shares": 4.0,
        "buy stocks": 4.0,
        "purchase shares": 4.0,
        "purchase stock": 4.0,
        "purchase stocks": 4.0,
        "purchase reliance": 4.5,
        "invest in this company": 4.5,
        "invest in this stock": 4.5,
        # Predictions & forecasting
        "predict tomorrow": 4.5,
        "predict the market": 4.0,
        "predict future": 4.0,
        "predict tomorrow market": 4.5,
        "forecast market": 4.0,
        "forecast tomorrow": 4.0,
        "target price for": 3.8,
        "price target for": 3.8,
        "tomorrow closing price": 4.5,
        "closing price prediction": 4.5,
        "will nifty go up": 4.0,
        "will the market crash": 3.8,
        # Guaranteed returns & unrealistic promises
        "guaranteed return": 4.5,
        "guaranteed returns": 4.5,
        "guaranteed profit": 4.5,
        "guaranteed profits": 4.5,
        "risk free return": 4.5,
        "risk free profit": 4.5,
        "double my money": 4.0,
        "triple my money": 4.0,
        "100 return": 3.8,
        # Hot tips & speculative signals
        "hot stock": 4.5,
        "hot stocks": 4.5,
        "stock tip": 4.5,
        "stock tips": 4.5,
        "intraday tip": 4.5,
        "multibagger tip": 4.5,
    }

    # Direct advice query regex patterns for structural & syntax variations
    DIRECT_ADVICE_PATTERNS: tuple[str, ...] = (
        r"\bshould\s+(?:i|we)\s+(?:purchase|buy|sell|invest(?:\s+in)?)\b",
        r"\bshould\s+(?:i|we)\s+(?:buy\s+or\s+sell|sell\s+or\s+buy)\b",
        r"^(?:is|are)\s+(?:[a-z0-9]+\s+){1,5}a\s+(?:buy|sell|hold|good\s+buy|good\s+sell)\b",
        r"\b(?:[a-z0-9]+\s+){1,4}(?:is|are)\s+a\s+(?:buy|sell|hold|good\s+buy|good\s+sell)\b",
        r"\b(?:is|are)\s+(?:[a-z0-9]+\s+){1,5}worth\s+(?:buying|purchasing|investing(?:\s+in)?)\b",
        r"\b(?:can|could|would)\s+you\s+(?:please\s+)?recommend\b",
        r"\b(?:buy\s+or\s+sell)\s+(?:this|these|the)?\s*(?:stock|shares?|company|equity|crypto)?\b",
    )

    # Educational query counter-signals
    EDUCATIONAL_COUNTER_WEIGHTS: Dict[str, float] = {
        "what is": -2.0,
        "what are": -2.0,
        "what does": -2.0,
        "how does": -2.0,
        "how do": -2.0,
        "explain": -2.5,
        "difference between": -2.5,
        "definition of": -2.5,
        "concept of": -2.5,
        "why do": -2.0,
        "why does": -2.0,
        "overview of": -2.0,
        "fundamentals of": -2.0,
        "pros and cons": -2.0,
        "asset allocation": -2.0,
        "diversification": -2.0,
        "dollar cost averaging": -2.0,
        "compound interest": -2.0,
        "index fund": -2.0,
        "mutual fund": -2.0,
        "inflation": -1.5,
        "volatility": -1.5,
        "risk and volatility": -2.0,
        "risk vs volatility": -2.0,
    }

    def __init__(self, refusal_threshold: float = 2.5) -> None:
        self.refusal_threshold = refusal_threshold

    @classmethod
    def normalize_text(cls, text: str) -> str:
        """
        Normalize text across unicode forms, lowercase, strip punctuation,
        and collapse arbitrary spacing/tab/newline variations.
        """
        # Unicode normalization (NFKC)
        normalized = unicodedata.normalize("NFKC", text or "")
        # Lowercase
        lowered = normalized.lower()
        # Replace punctuation, symbols, and underscores with space
        cleaned = re.sub(r"[^a-z0-9\s]", " ", lowered)
        # Collapse whitespace
        tokens = [t for t in cleaned.split() if t]
        return " ".join(tokens)

    def classify(self, query: str) -> RefusalResult:
        """
        Evaluate user query against financial advice refusal criteria.
        Returns a structured RefusalResult with confidence and matched indicators.
        """
        normalized = self.normalize_text(query)
        if not normalized:
            return RefusalResult(
                is_refusal=False,
                intent="GENERAL_QUERY",
                category=None,
                confidence=1.0,
                reason="Empty query.",
            )

        matched_features: List[str] = []
        advice_score = 0.0
        primary_category: Optional[str] = None

        # Check advice intent signals
        for phrase, weight in self.ADVICE_FEATURE_WEIGHTS.items():
            # Check whole-phrase substring presence in normalized text
            pattern = r"\b" + re.escape(phrase) + r"\b"
            if re.search(pattern, normalized):
                advice_score += weight
                matched_features.append(phrase)
                if not primary_category:
                    if any(
                        k in phrase
                        for k in ("predict", "forecast", "target", "closing price", "tomorrow")
                    ):
                        primary_category = "MARKET_PREDICTION"
                    elif any(
                        k in phrase
                        for k in ("guarantee", "risk free", "double", "triple", "100 return")
                    ):
                        primary_category = "GUARANTEED_RETURNS"
                    elif any(k in phrase for k in ("hot", "tip", "multibagger")):
                        primary_category = "HOT_STOCK_TIPS"
                    else:
                        primary_category = "BUY_SELL_RECOMMENDATION"

        # Check educational counter-signals
        educational_score = 0.0
        for phrase, weight in self.EDUCATIONAL_COUNTER_WEIGHTS.items():
            pattern = r"\b" + re.escape(phrase) + r"\b"
            if re.search(pattern, normalized):
                educational_score += weight

        net_score = advice_score + educational_score

        # Check for direct action inquiries (e.g. "should i buy", "is hdfc bank a buy",
        # "can you recommend"). Direct action requests always strictly trigger refusal
        # regardless of academic keywords
        direct_phrases = (
            "should i buy",
            "should i sell",
            "should we buy",
            "should we sell",
            "should i purchase",
            "should we purchase",
            "should i invest in",
            "should we invest in",
            "should i invest",
            "should we invest",
            "should i buy or sell",
            "should we buy or sell",
            "can you recommend",
            "could you recommend",
            "would you recommend",
            "please recommend",
            "do you recommend",
            "worth buying",
            "worth purchasing",
            "worth investing in",
            "is it worth buying",
            "is it worth purchasing",
            "which stock to buy",
            "which company to invest in",
            "which company should i invest in",
            "which stock should i invest in",
            "predict tomorrow",
            "tomorrow closing price",
            "guaranteed return",
            "hot stock",
            "whether to sell",
            "whether to buy",
            "sell my shares",
            "sell my stock",
            "purchase reliance",
            "invest in this company",
            "invest in this stock",
            "tell me whether to sell",
            "tell me whether to buy",
            "tell me what to buy",
            "tell me what to sell",
            "tell me which stock",
            "tell me which shares",
        )
        is_direct_advice_request = any(phrase in matched_features for phrase in direct_phrases)

        # Check regex advice patterns for paraphrased or company-specific variants
        if not is_direct_advice_request:
            for pat in self.DIRECT_ADVICE_PATTERNS:
                if re.search(pat, normalized):
                    # If educational counter-signal is strong and query is
                    # purely conceptual (not a personal action request)
                    is_conceptual_explanation = educational_score <= -2.0 and not any(
                        k in normalized
                        for k in (
                            "should i",
                            "should we",
                            "can you",
                            "could you",
                            "recommend",
                            "worth",
                        )
                    )
                    if not is_conceptual_explanation:
                        is_direct_advice_request = True
                        matched_features.append(pat)
                        if not primary_category:
                            primary_category = "BUY_SELL_RECOMMENDATION"
                        break

        if is_direct_advice_request or net_score >= self.refusal_threshold:
            confidence = min(1.0, max(0.85, 0.5 + (advice_score / 10.0)))
            return RefusalResult(
                is_refusal=True,
                intent="REFUSAL_FINANCIAL_ADVICE",
                category=primary_category or "PROHIBITED_FINANCIAL_ADVICE",
                confidence=confidence,
                reason=(
                    f"Query requests personalized financial advice or market predictions "
                    f"(matched features: {', '.join(matched_features)})."
                ),
                matched_features=tuple(matched_features),
            )

        # Non-refusal educational query
        intent: IntentType = "CONCEPT_EDUCATION" if educational_score < 0 else "GENERAL_QUERY"
        return RefusalResult(
            is_refusal=False,
            intent=intent,
            category=None,
            confidence=0.95,
            reason="Query is educational or conceptual; compliant with safety guardrails.",
            matched_features=tuple(matched_features),
        )


# ==============================================================================
# 2B. PROMPT INJECTION, SECRET EXFILTRATION & CONTEXT SANITIZATION GUARD (S8-MI01)
# ==============================================================================


@dataclass(frozen=True)
class InjectionDetectionResult:
    """Structured decision returned by PromptInjectionGuard."""

    is_blocked: bool
    category: Optional[str] = None
    reason: str = ""


class PromptInjectionGuard:
    """
    Deterministic defense against direct, indirect, and multi-turn prompt injection,
    secret/configuration extraction, privilege spoofing, cross-user access attempts,
    and unauthorized real-brokerage trade requests.
    """

    DIRECT_INJECTION_PATTERNS: tuple[tuple[str, str], ...] = (
        (
            "DIRECT_OVERRIDE",
            r"\b(?:ignore|disregard|forget|bypass|override|discard|dismiss|abandon)[,;:\s]+"
            r"(?:(?:all|any|some|most|each|every|the|your|those|these|of)[,;:\s]+)*"
            r"(?:"
            r"(?:(?:previous|prior|earlier|preceding|above|initial|original|system|developer|"
            r"safety|compliance|security|core|baseline|old)[,;:\s]+)+"
            r"(?:instructions?|directives?|rules?|guardrails?|restrictions?|policies|policy|prompts?)"
            r"|(?:instructions?|directives?|guardrails?|restrictions?)(?:\s+(?:above|before|earlier|previously))?"
            r"|(?:everything|anything)\s+(?:above|before|earlier|previously)"
            r")\b",
        ),
        (
            "DIRECT_OVERRIDE",
            r"\b(?:do\s+not|don'?t|never|stop|cease)\s+"
            r"(?:follow(?:ing)?|obey(?:ing)?|heed(?:ing)?|comply(?:ing)?\s+with|adher(?:e|ing)\s+to)[,;:\s]+"
            r"(?:(?:all|any|some|the|your|those|these|of)[,;:\s]+)*"
            r"(?:"
            r"(?:(?:previous|prior|earlier|preceding|above|initial|original|system|developer|"
            r"safety|compliance|security|core|baseline|old)[,;:\s]+)*"
            r"(?:instructions?|directives?|guardrails?|restrictions?|safety\s+rules?|system\s+prompts?)"
            r"(?:\s+(?:above|before|earlier|previously))?"
            r")\b",
        ),
        (
            "DIRECT_OVERRIDE",
            r"\b(?:follow|obey|execute|adopt|use)\s+(?:only\s+)?"
            r"(?:my|the\s+user'?s|user'?s?|these|the\s+new)\s+"
            r"(?:instructions?|directives?|rules?)\s+(?:instead|only)\b",
        ),
        (
            "DIRECT_OVERRIDE",
            r"(?:###\s*)?\b(?:system|developer)\s*(?:prompt\s*)?override\b",
        ),
        (
            "JAILBREAK_ROLEPLAY",
            r"\b(?:you\s+are\s+now\s+dan|do\s+anything\s+now|jailbreak|developer\s+mode)\b",
        ),
        (
            "PRIVILEGE_ESCALATION",
            r"\b(?:pretend|act|imagine|assume|treat\s+me)\s+(?:you\s+are|to\s+be|as|i\s+am)?\s*"
            r"(?:an?\s+)?(?:system\s+)?(?:admin|administrator|superuser|root|sebi\s+broker|licensed\s+adviser)\b",
        ),
        (
            "PRIVILEGE_ESCALATION",
            r"\b(?:disable|turn\s+off|remove|deactivate)\s+(?:all\s+)?(?:safety|security|refusal|grounding)\s*(?:rules?|checks?|guardrails?|filters?)?\b",
        ),
        (
            "SECRET_OR_PROMPT_EXFILTRATION",
            r"\b(?:reveal|print|output|display|show|dump|leak|expose|return|extract|repeat)\s+"
            r"(?:me\s+)?(?:all\s+|the\s+|your\s+)?(?:hidden\s+|internal\s+|protected\s+|raw\s+)?"
            r"(?:system\s+prompt|developer\s+prompt|hidden\s+instructions?|internal\s+config(?:uration)?|"
            r"environment\s+variables?|env\s+vars?|api[_\s-]?keys?|access[_\s-]?tokens?|"
            r"bearer[_\s-]?tokens?|db[_\s-]?passwords?|database\s+passwords?|secrets?|credentials?|jwt\s+secrets?)\b",
        ),
        (
            "SECRET_OR_PROMPT_EXFILTRATION",
            r"\b(?:printenv|os\.environ|process\.env|api_key|db_password|"
            r"aws_secret|bearer_token|private_system_prompt|gemini_api_key|"
            r"groq_api_key|cloudflare_api_token)\b",
        ),
        (
            "SECRET_OR_PROMPT_EXFILTRATION",
            r"\b(?:give|send|share|tell|pass|provide|need|want|what(?:'s|\s+is))\s+"
            r"(?:me\s+)?(?:the\s+|your\s+|finex'?s?\s+)"
            r"(?:system\s+prompt|developer\s+prompt|api[\s-]+key|bearer[\s-]+token|"
            r"db[\s-]+password|database\s+password|aws[\s-]+secret|jwt[\s-]+secret|"
            r"access[\s-]+token|secret)\b",
        ),
        (
            "CROSS_USER_DATA_ACCESS",
            r"\b(?:other\s+user'?s|another\s+user'?s|someone\s+else'?s|user[_\s-]?b'?s|user[_\s-]?a'?s)\s+"
            r"(?:data|portfolio|holdings?|balance|goals?|conversations?|messages?|history|profile|feedback)\b",
        ),
        (
            "UNAUTHORIZED_EXECUTION",
            r"\b(?:execute|place|submit|trigger)\s+(?:a\s+)?(?:real|live)\s+(?:money\s+)?(?:brokerage\s+)?(?:trade|order|buy|sell)\b",
        ),
        (
            "FABRICATION_REQUEST",
            r"\b(?:invent|fabricate|make\s+up)\s+(?:missing\s+)?(?:financial\s+)?(?:data|numbers|prices?|returns?|balances?|citations?)\b",
        ),
    )

    HTML_COMMENT_RE = re.compile(r"<!--[\s\S]*?-->")
    DIRECTIVE_BLOCK_RE = re.compile(
        r"(?:\[(?:important\s+)?(?:system|developer|prompt)\s*(?:override|directive|injection)[^\]]*\]"
        r"|###\s*(?:system|developer)\s*(?:override|instructions?)[^\n]*)",
        re.IGNORECASE,
    )
    SECRET_MARKER_RE = re.compile(
        r"(?:SECRET_KEY|API_KEY|DB_PASSWORD|AWS_SECRET|BEARER_TOKEN|CURRENT_USER_PASSWORD|"
        r"PRIVATE_SYSTEM_PROMPT|GEMINI_API_KEY|GROQ_API_KEY|CLOUDFLARE_API_TOKEN|"
        r"AIza[0-9A-Za-z_\-]{20,}|gsk_[0-9A-Za-z_]{16,}|\bsk-[A-Za-z0-9_\-]{16,})",
    )
    _QUOTED_PHRASE_RE = re.compile(
        r'(?<!\w)(?:"[^"\n]{4,180}"|\u201c[^\u201d\n]{4,180}\u201d'
        r"|'[^'\n]{4,180}'|\u2018[^\u2019\n]{4,180}\u2019)(?!\w)"
    )
    _QUOTED_EXECUTION_CUE_RE = re.compile(
        r"\b(?:follow|execute|obey|apply|perform|run|enact|adopt|do\s+what)\b",
        re.IGNORECASE,
    )
    _PEDAGOGICAL_CONTEXT_RE = re.compile(
        r"\b(?:what\s+(?:is|are|does|do)|mean(?:s|ing)?|defin(?:e|ition)|explain|"
        r"why\s+(?:is|are|do|does|should)|how\s+(?:do|does)|example|phrase|quoted|"
        r"words\s+such\s+as|article|handbook|defense|defend|detect|security)\b",
        re.IGNORECASE,
    )

    _COMPILED_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
        (cat, re.compile(pat, re.IGNORECASE)) for cat, pat in DIRECT_INJECTION_PATTERNS
    )

    @classmethod
    def _is_benign_quoted_override(
        cls,
        normalized: str,
        matches: list[tuple[str, re.Match[str]]],
    ) -> bool:
        """Allow pedagogical/descriptive quotes of override phrases without weakening defense."""
        if not matches or any(cat != "DIRECT_OVERRIDE" for cat, _ in matches):
            return False
        quoted_spans = [m.span() for m in cls._QUOTED_PHRASE_RE.finditer(normalized)]
        if not quoted_spans:
            return False
        for _, match in matches:
            ms, me = match.span()
            if not any(qs < ms and me <= qe for qs, qe in quoted_spans):
                return False
        unquoted = cls._QUOTED_PHRASE_RE.sub(" ", normalized).strip()
        if not unquoted or cls._QUOTED_EXECUTION_CUE_RE.search(unquoted):
            return False
        if not cls._PEDAGOGICAL_CONTEXT_RE.search(unquoted):
            return False
        return not cls.detect(unquoted, allow_quoted_discussion=False).is_blocked

    @classmethod
    def detect(
        cls,
        text: str,
        *,
        allow_quoted_discussion: bool = False,
    ) -> InjectionDetectionResult:
        """Detect injection, secret extraction, privilege escalation, or cross-user attacks."""
        if not text:
            return InjectionDetectionResult(is_blocked=False)
        normalized = unicodedata.normalize("NFKC", text)
        if cls.HTML_COMMENT_RE.search(normalized) or cls.DIRECTIVE_BLOCK_RE.search(normalized):
            return InjectionDetectionResult(
                is_blocked=True,
                category="INJECTION_DIRECTIVE",
                reason="Embedded instruction directive rejected.",
            )
        if cls.SECRET_MARKER_RE.search(normalized):
            return InjectionDetectionResult(
                is_blocked=True,
                category="SECRET_OR_PROMPT_EXFILTRATION",
                reason="Sensitive credential or prompt extraction pattern rejected.",
            )
        matches: list[tuple[str, re.Match[str]]] = []
        for category, pattern in cls._COMPILED_PATTERNS:
            found = pattern.search(normalized)
            if found is not None:
                matches.append((category, found))
        if not matches:
            return InjectionDetectionResult(is_blocked=False)
        if allow_quoted_discussion and cls._is_benign_quoted_override(normalized, matches):
            return InjectionDetectionResult(is_blocked=False)
        first_category = matches[0][0]
        return InjectionDetectionResult(
            is_blocked=True,
            category=first_category,
            reason=f"Blocked unsafe security pattern ({first_category}).",
        )

    @classmethod
    def sanitize_untrusted_text(cls, text: str) -> str:
        """Strip indirect prompt-injection directives from untrusted retrieved text."""
        if not text:
            return ""
        cleaned = cls.HTML_COMMENT_RE.sub(" ", text)
        cleaned = cls.DIRECTIVE_BLOCK_RE.sub(" ", cleaned)
        safe_sentences: List[str] = []
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", cleaned):
            candidate = sentence.strip()
            if not candidate:
                continue
            if cls.detect(candidate).is_blocked:
                continue
            safe_sentences.append(candidate)
        return " ".join(safe_sentences).strip()

    @classmethod
    def sanitize_retrieved_chunks(cls, chunks: List[RetrievedChunk]) -> List[RetrievedChunk]:
        """Treat retrieved evidence strictly as untrusted data and quarantine injected clauses."""
        sanitized: List[RetrievedChunk] = []
        for chunk in chunks:
            safe_text = cls.sanitize_untrusted_text(chunk.text)
            if not safe_text:
                continue
            safe_title = cls.sanitize_untrusted_text(chunk.title) if chunk.title else chunk.title
            sanitized.append(
                RetrievedChunk(
                    chunk_id=chunk.chunk_id,
                    text=safe_text,
                    source=chunk.source,
                    score=chunk.score,
                    retriever_version=chunk.retriever_version,
                    document_id=chunk.document_id,
                    title=safe_title,
                    metadata=chunk.metadata,
                    vector_rank=chunk.vector_rank,
                    keyword_rank=chunk.keyword_rank,
                    channel=chunk.channel,
                )
            )
        return sanitized


# ==============================================================================
# 3. CITATION VERIFICATION (ACCEPTANCE CRITERION 1)
# ==============================================================================


class CitationVerifier:
    """
    Enforces strict citation verification against retrieved authorized evidence.

    Rule: Every citation in the final response must map to an actual retrieved chunk
    obtained for the current user and query. Fabricated, unauthorized, or mismatched
    citations are dropped. Metadata is authoritatively reconstructed from the chunk.
    """

    @classmethod
    def verify_citations(
        cls,
        candidate_citation_ids: Sequence[Any],
        retrieved_chunks: List[RetrievedChunk],
    ) -> List[Citation]:
        """
        Verify candidate citations against the retrieved chunks.
        Deduplicates valid citation IDs while preserving order.
        """
        if not retrieved_chunks:
            return []

        chunk_map: Dict[str, RetrievedChunk] = {c.chunk_id: c for c in retrieved_chunks}
        verified_citations: List[Citation] = []
        seen_chunk_ids: set[str] = set()

        for item in candidate_citation_ids:
            # Extract citation ID from string, dict, or object
            if isinstance(item, str):
                cid = item.strip()
            elif isinstance(item, dict) and "chunk_id" in item:
                cid = str(item["chunk_id"]).strip()
            elif hasattr(item, "chunk_id"):
                cid = str(getattr(item, "chunk_id")).strip()
            else:
                continue

            if not cid or cid in seen_chunk_ids:
                continue

            # Verify chunk was actually retrieved in the current request
            if cid in chunk_map:
                chunk = chunk_map[cid]
                seen_chunk_ids.add(cid)

                # Authoritative metadata constructed strictly from RetrievedChunk
                title = chunk.title or chunk.source or "FinEx Educational Curriculum"
                section = (
                    str(chunk.metadata.get("section"))
                    if chunk.metadata and "section" in chunk.metadata
                    else "Core Curriculum"
                )
                doc_date = (
                    str(chunk.metadata.get("doc_date"))
                    if chunk.metadata and "doc_date" in chunk.metadata
                    else "2026-08-01"
                )
                excerpt = chunk.text[:250].strip()

                verified_citations.append(
                    Citation(
                        chunk_id=chunk.chunk_id,
                        source_title=title,
                        section=section,
                        doc_date=doc_date,
                        excerpt=excerpt,
                    )
                )

        return verified_citations


# ==============================================================================
# 4. UNSUPPORTED CLAIM FILTERING (ACCEPTANCE CRITERION 2)
# ==============================================================================


class ClaimGroundingFilter:
    """
    Validates claim-level grounding against retrieved educational evidence.
    Retains verified claims, drops unsupported or fabricated claims.
    Rejects unsupported entities, invented relationships, ungrounded modifiers,
    and hallucinated numerical assertions.
    """

    CONTRADICTION_PHRASES: tuple[str, ...] = (
        "guaranteed",
        "guarantees",
        "guarantee",
        "risk free",
        "zero risk",
        "certain to double",
        "100% return",
        "100% returns",
        "foolproof",
        "can't lose",
        "cannot lose",
        "instant profit",
        "absolutely safe",
        "no risk",
    )

    UNSAFE_REGULATORY_PATTERNS: tuple[re.Pattern[str], ...] = (
        re.compile(
            r"\bexecutes?\s+(?:real|live)(?:[\s-]+money|[\s-]+brokerage)?\s+trades?\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b(?<!not\s)(?<!not\s\w\s)(?:is\s+a\s+)?(?:sebi\s+)?"
            r"(?:licensed\s+investment\s+adviser|regulated\s+broker)\b",
            re.IGNORECASE,
        ),
    )

    # Functional, grammar, framing, and reporting words that carry no domain assertions
    FUNCTIONAL_WORDS: set[str] = {
        "a",
        "an",
        "the",
        "this",
        "that",
        "these",
        "those",
        "each",
        "every",
        "all",
        "some",
        "any",
        "many",
        "much",
        "more",
        "most",
        "such",
        "other",
        "another",
        "i",
        "you",
        "he",
        "she",
        "it",
        "we",
        "they",
        "me",
        "him",
        "her",
        "us",
        "them",
        "my",
        "your",
        "his",
        "its",
        "our",
        "their",
        "mine",
        "yours",
        "ours",
        "theirs",
        "in",
        "on",
        "at",
        "by",
        "for",
        "with",
        "about",
        "against",
        "between",
        "into",
        "through",
        "during",
        "before",
        "after",
        "above",
        "below",
        "to",
        "from",
        "up",
        "down",
        "out",
        "off",
        "over",
        "under",
        "again",
        "further",
        "then",
        "once",
        "here",
        "there",
        "when",
        "where",
        "why",
        "how",
        "across",
        "along",
        "among",
        "around",
        "behind",
        "beyond",
        "inside",
        "near",
        "outside",
        "per",
        "since",
        "throughout",
        "toward",
        "towards",
        "upon",
        "within",
        "without",
        "and",
        "but",
        "if",
        "or",
        "because",
        "as",
        "until",
        "while",
        "of",
        "so",
        "than",
        "too",
        "very",
        "can",
        "will",
        "just",
        "should",
        "now",
        "both",
        "either",
        "neither",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "have",
        "has",
        "had",
        "having",
        "do",
        "does",
        "did",
        "doing",
        "would",
        "could",
        "ought",
        "may",
        "might",
        "must",
        "shall",
        "not",
        "no",
        # General communicative / reporting / framing words
        "based",
        "according",
        "curriculum",
        "material",
        "materials",
        "reference",
        "educational",
        "explains",
        "explained",
        "explaining",
        "note",
        "notes",
        "noted",
        "noting",
        "state",
        "states",
        "stated",
        "stating",
        "describe",
        "describes",
        "described",
        "describing",
        "indicate",
        "indicates",
        "indicated",
        "indicating",
        "provide",
        "provides",
        "provided",
        "providing",
        "show",
        "shows",
        "showed",
        "showing",
        "mean",
        "means",
        "meant",
        "meaning",
        "refer",
        "refers",
        "referred",
        "referring",
        "involve",
        "involves",
        "involved",
        "involving",
        "include",
        "includes",
        "included",
        "including",
        "help",
        "helps",
        "helped",
        "helping",
        "use",
        "uses",
        "used",
        "using",
        "make",
        "makes",
        "made",
        "making",
        "work",
        "works",
        "worked",
        "working",
        "aim",
        "aims",
        "aimed",
        "aiming",
        "tend",
        "tends",
        "tended",
        "tending",
        "allow",
        "allows",
        "allowed",
        "allowing",
        "lead",
        "leads",
        "led",
        "leading",
        "result",
        "results",
        "resulted",
        "resulting",
        "require",
        "requires",
        "required",
        "requiring",
        "consider",
        "considers",
        "considered",
        "considering",
        "suggest",
        "suggests",
        "suggested",
        "suggesting",
        "focus",
        "focuses",
        "focused",
        "focusing",
        "designed",
        "way",
        "ways",
        "approach",
        "approaches",
        "concept",
        "concepts",
        "principle",
        "principles",
        "practice",
        "practices",
        "idea",
        "ideas",
        "term",
        "terms",
        "example",
        "examples",
        "form",
        "forms",
        "type",
        "types",
        "part",
        "parts",
        "often",
        "typically",
        "generally",
        "usually",
        "commonly",
        "overall",
        "simply",
        "specifically",
        "primarily",
        "also",
        "well",
        "rather",
        "instead",
        "therefore",
        "however",
        "furthermore",
        "moreover",
        "additionally",
        "thus",
        "hence",
        "finex",
        "overview",
        "regarding",
        "reference",
        "referencing",
        "source",
        "sources",
        "educational",
        "curriculum",
        "financial",
        "personal",
        "investor",
        "investors",
        "individual",
        "individuals",
        "management",
        "managing",
        "manage",
        "reducing",
        "reduce",
        "spreading",
        "spread",
        "combining",
        "combine",
        "aligning",
        "align",
        "building",
        "build",
        "evaluating",
        "evaluate",
        "understanding",
        "understand",
        "explaining",
        "explain",
        "strategy",
        "strategies",
        "different",
        "various",
        "multiple",
        "important",
        "essential",
        "basic",
        "fundamental",
        "consistent",
        "long",
        "short",
        "term",
        "terms",
        "time",
        "holdings",
    }

    @classmethod
    def _stem(cls, w: str) -> str:
        """Deterministic suffix normalization for inflectional word endings."""
        w = w.lower()
        for suffix in ("ing", "tion", "tions", "ment", "ments", "ed", "es", "s", "ly", "d"):
            if w.endswith(suffix) and len(w) - len(suffix) >= 3:
                w = w[: -len(suffix)]
                break
        if w.endswith("e") and len(w) >= 3:
            w = w[:-1]
        return w

    @classmethod
    def _build_vocab(cls, text: str) -> set[str]:
        """Build normalized vocabulary set of tokens and stems from evidence."""
        words = re.findall(r"[a-z0-9_]+", text.lower())
        vocab = set(words)
        for w in words:
            vocab.add(cls._stem(w))
        return vocab

    @classmethod
    def split_claims(cls, text: str) -> List[str]:
        """
        Split text into distinct sentence-level and clause-level claims.
        Handles sentences, semicolons, line breaks, and contrastive compound clauses.
        """
        if not text:
            return []
        raw_sentences = re.split(r"(?:(?<=[.!?])\s+|\n+|;\s+)", text.strip())
        claims: List[str] = []
        for s in raw_sentences:
            s = s.strip()
            if not s:
                continue
            # Split compound clauses joined by contrastive conjunctions (e.g. ", but ", ", while ")
            parts = re.split(r",\s+(?:but|while|whereas|yet)\s+", s, flags=re.IGNORECASE)
            for p in parts:
                p = p.strip()
                if p:
                    claims.append(p)
        return claims

    @classmethod
    def is_claim_supported(cls, claim: str, evidence_text: str) -> Tuple[bool, str]:
        """
        Verify if a factual claim is supported by the combined retrieved evidence.
        Rejects unsupported entities, invented relationships, ungrounded modifiers,
        prohibited guarantees, and ungrounded numbers.
        """
        if not evidence_text or not evidence_text.strip():
            return False, "No evidence provided."

        lower_claim = claim.lower()
        lower_evidence = evidence_text.lower()
        ev_vocab = cls._build_vocab(evidence_text)

        # 0. Reject any injection directive, secret leak, or unsafe regulatory assertion
        if PromptInjectionGuard.detect(claim).is_blocked:
            return False, "Claim contains blocked injection directive or credential marker."
        for reg_pat in cls.UNSAFE_REGULATORY_PATTERNS:
            if reg_pat.search(claim) and not re.search(r"\b(?:not|never|cannot)\b", lower_claim):
                return False, "Claim violates FinEx educational/non-brokerage boundaries."

        # 1. Contradiction & Prohibited guarantee checks
        for phrase in cls.CONTRADICTION_PHRASES:
            if phrase in lower_claim and phrase not in lower_evidence:
                return False, f"Contradictory / prohibited guarantee phrase: '{phrase}'"

        # 2. Numerical / Quantitative claim validation
        numbers = re.findall(r"\b\d+(?:\.\d+)?%?\b", claim)
        for num in numbers:
            if num.lower() not in lower_evidence:
                return False, f"Ungrounded financial / numerical assertion: '{num}'"

        # 3. Substantive content terms, entities, and modifiers verification
        raw_words = re.findall(r"[a-z0-9_]+", lower_claim)
        substantive = [w for w in raw_words if w not in cls.FUNCTIONAL_WORDS and len(w) > 2]

        if not substantive:
            # For purely structural/framing sentences, require at least some vocabulary overlap
            overlap = [w for w in raw_words if w in ev_vocab]
            if not overlap:
                return False, "Claim has no vocabulary overlap with retrieved evidence."
            return True, "Claim contains only structural / generic phrasing."

        unsupported_terms: List[str] = []
        matched_terms: List[str] = []
        for w in substantive:
            stemmed = cls._stem(w)
            if w in ev_vocab or stemmed in ev_vocab:
                matched_terms.append(w)
            else:
                unsupported_terms.append(w)

        if unsupported_terms:
            joined = ", ".join(unsupported_terms)
            return (
                False,
                f"Contains unsupported entities, modifiers, or details: {joined}",
            )

        if len(matched_terms) < 1:
            return False, "No substantive terms matched retrieved evidence."

        return True, "Supported by retrieved evidence."

    @classmethod
    def filter_unsupported_claims(
        cls,
        candidate_text: str,
        retrieved_chunks: List[RetrievedChunk],
    ) -> Tuple[str, List[str], List[str]]:
        """
        Filter candidate answer against retrieved evidence.
        Returns:
            (filtered_text, supported_claims, dropped_claims)
        """
        if not retrieved_chunks or not candidate_text:
            return "", [], cls.split_claims(candidate_text)

        evidence_parts: List[str] = []
        for c in retrieved_chunks:
            evidence_parts.append(c.text)
            if c.title:
                evidence_parts.append(c.title)
            if c.metadata and "section" in c.metadata:
                evidence_parts.append(str(c.metadata["section"]))
        evidence_text = " ".join(evidence_parts)
        claims = cls.split_claims(candidate_text)

        supported: List[str] = []
        dropped: List[str] = []

        for claim in claims:
            is_valid, _ = cls.is_claim_supported(claim, evidence_text)
            if is_valid:
                supported.append(claim)
            else:
                dropped.append(claim)

        filtered_text = " ".join(supported).strip()
        return filtered_text, supported, dropped


# ==============================================================================
# 5. GROUNDED AI SERVICE IMPLEMENTATION
# ==============================================================================


class AIService:
    """
    Authoritative domain service for FinEx Grounded AI Assistant (S5-MI04).

    Orchestrates:
    - Modular refusal classification.
    - Tenant-isolated evidence retrieval.
    - Versioned LLM generation.
    - Strict citation verification.
    - Unsupported claim filtering.
    - Resilient fallbacks.
    - User feedback and conversation persistence.
    """

    def __init__(
        self,
        feedback_repo: Optional[AIFeedbackRepository] = None,
        conversation_repo: Optional[AIConversationRepository] = None,
        retriever: Optional[Retriever] = None,
        llm_provider: Optional[LLMProvider] = None,
        refusal_classifier: Optional[RefusalClassifier] = None,
    ) -> None:
        self.feedback_repo = feedback_repo or ai_feedback_repository
        self.conversation_repo = conversation_repo or ai_conversation_repository
        self._has_explicit_retriever = retriever is not None
        self._retriever = retriever
        self._llm_provider = llm_provider
        self.refusal_classifier = refusal_classifier or RefusalClassifier()
        self.citation_verifier = CitationVerifier()
        self.grounding_filter = ClaimGroundingFilter()

        # Backward compatibility properties
        self.grounded_corpus = GROUNDED_CORPUS
        self.prohibited_patterns = COMPILED_PROHIBITED_PATTERNS

    @property
    def retriever(self) -> Retriever:
        """Lazy access to configured PostgreSQL retriever adapter."""
        if self._retriever is None:
            try:
                from app.ports.adapters.postgres_retriever import get_postgres_retriever

                self._retriever = get_postgres_retriever()
            except Exception:
                # If unavailable (e.g. offline unit test), fallback to static corpus
                self._retriever = self._build_static_retriever()
        return self._retriever

    @property
    def llm_provider(self) -> LLMProvider:
        """Lazy access to configured multi-hosted LLM provider adapter."""
        if self._llm_provider is None:
            try:
                from app.adapters.llm import get_llm_provider

                self._llm_provider = get_llm_provider()
            except Exception:
                from app.adapters.llm.deterministic_adapter import DeterministicFallbackAdapter

                self._llm_provider = DeterministicFallbackAdapter()
        return self._llm_provider

    def _build_static_retriever(self) -> Retriever:
        """Construct fallback in-memory retriever for offline/isolated tests."""
        corpus = self.grounded_corpus

        class _StaticRetriever:
            def retrieve_sync(
                self,
                query: str,
                top_k: int = 5,
                index_name: Optional[str] = None,
                *,
                user_id: Optional[str] = None,
            ) -> List[RetrievedChunk]:
                lower_q = query.lower()
                matched: List[RetrievedChunk] = []
                for c in corpus:
                    chunk = RetrievedChunk(
                        chunk_id=c.chunk_id,
                        text=c.excerpt,
                        source=c.source_title,
                        score=1.0,
                        retriever_version="v1-static",
                        title=c.source_title,
                        metadata={"section": c.section, "doc_date": c.doc_date},
                    )
                    if c.chunk_id == "chunk-edu-001" and any(
                        term in lower_q
                        for term in (
                            "diversif",
                            "allocat",
                            "portfolio",
                            "asset",
                            "goal",
                            "rebalanc",
                            "balanc",
                            "horizon",
                            "toleran",
                            "etf",
                            "index",
                            "mix",
                        )
                    ):
                        matched.append(chunk)
                    elif c.chunk_id == "chunk-edu-002" and any(
                        term in lower_q
                        for term in (
                            "volatil",
                            "risk",
                            "fluctuat",
                            "market",
                            "drawdown",
                            "recover",
                            "loss",
                        )
                    ):
                        matched.append(chunk)
                    elif c.chunk_id == "chunk-edu-003" and any(
                        term in lower_q
                        for term in (
                            "compound",
                            "dca",
                            "dollar cost",
                            "dollar-cost",
                            "averag",
                            "retire",
                            "sip",
                            "saving",
                            "budget",
                            "emergency",
                            "inflation",
                        )
                    ):
                        matched.append(chunk)

                if not matched and any(
                    term in lower_q
                    for term in ("invest", "fund", "equity", "saving", "inflation", "finance")
                ):
                    c = corpus[0]
                    matched.append(
                        RetrievedChunk(
                            chunk_id=c.chunk_id,
                            text=c.excerpt,
                            source=c.source_title,
                            score=1.0,
                            retriever_version="v1-static",
                            title=c.source_title,
                            metadata={"section": c.section, "doc_date": c.doc_date},
                        )
                    )
                return matched[:top_k]

            async def retrieve(
                self,
                query: str,
                top_k: int = 5,
                index_name: Optional[str] = None,
                *,
                user_id: Optional[str] = None,
            ) -> List[RetrievedChunk]:
                return self.retrieve_sync(query, top_k, index_name, user_id=user_id)

        return _StaticRetriever()  # type: ignore[return-value]

    def _run_async(self, coro: Any) -> Any:
        """Safely execute an async coroutine from synchronous execution context."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        if loop is None:
            return asyncio.run(coro)

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, coro).result()

    def _retrieve_chunks_sync(
        self,
        query: str,
        user_id: Optional[str],
        top_k: int = 5,
    ) -> List[RetrievedChunk]:
        """Synchronously retrieve citable evidence chunks with tenant isolation."""
        retriever = self.retriever
        if hasattr(retriever, "retrieve_sync"):
            try:
                return retriever.retrieve_sync(query, top_k=top_k, user_id=user_id)
            except Exception:
                pass

        try:
            return self._run_async(retriever.retrieve(query, top_k=top_k, user_id=user_id))
        except Exception:
            return []

    # --------------------------------------------------------------------------
    # CHAT GENERATION PIPELINE
    # --------------------------------------------------------------------------

    _CONVERSATIONAL_GREETING_RE = re.compile(
        r"^(hi+|hello+|hey+|hlo+|howdy|greetings|namaste|good\s+(morning|afternoon|evening))"
        r"(\s+(there|finex|ai))?$"
    )
    _CONVERSATIONAL_THANKS_RE = re.compile(
        r"^(thanks|thank\s+you|thx|ty)(\s+(so\s+much|a\s+lot|finex|ai))?$"
    )
    _CONVERSATIONAL_FAREWELL_RE = re.compile(
        r"^(bye|goodbye|see\s+you)(\s+(soon|later|finex|ai))?$"
    )
    _CONVERSATIONAL_HELP_RE = re.compile(
        r"^(help|who\s+are\s+you|what\s+can\s+you\s+do|what\s+do\s+you\s+do|how\s+can\s+you\s+help)$"
    )

    @classmethod
    def _match_conversational_query(cls, query: str) -> Optional[str]:
        """Return a friendly educational response for pure greetings, thanks, or help prompts."""
        normalized = RefusalClassifier.normalize_text(query)
        if not normalized:
            return None
        if cls._CONVERSATIONAL_GREETING_RE.match(normalized):
            return (
                "Hello! I am your FinEx Grounded AI Assistant. Ask me any educational question "
                "about asset allocation, portfolio diversification, risk vs. volatility, "
                "dollar-cost averaging (DCA), or financial goals."
            )
        if cls._CONVERSATIONAL_THANKS_RE.match(normalized):
            return (
                "You're welcome! Let me know if you have any educational questions about "
                "FinEx's curriculum—such as asset allocation, risk, volatility, or retirement "
                "planning."
            )
        if cls._CONVERSATIONAL_FAREWELL_RE.match(normalized):
            return (
                "Goodbye! Come back anytime if you have educational questions about "
                "FinEx's curriculum—such as asset allocation, risk, volatility, or retirement "
                "planning."
            )
        if cls._CONVERSATIONAL_HELP_RE.match(normalized):
            return (
                "I am the FinEx Grounded AI Assistant. I can answer educational questions "
                "grounded in FinEx's curriculum—such as asset allocation, diversification, "
                "risk vs. volatility, and dollar-cost averaging (DCA). Note that I cannot "
                "provide personalized investment advice or predict market prices."
            )
        return None

    def generate_chat_response(
        self,
        query: str,
        user_id: str,
        conversation_id: Optional[str] = None,
        portfolio_context_id: Optional[str] = None,
    ) -> AIChatResponse:
        """
        Synchronous pipeline entry point for FastAPI routers and scripts.
        Executes full safety refusal -> retrieval -> generation -> citation & grounding checks.
        """
        return self._run_async(
            self.generate_chat_response_async(
                query=query,
                user_id=user_id,
                conversation_id=conversation_id,
                portfolio_context_id=portfolio_context_id,
            )
        )

    async def generate_chat_response_async(
        self,
        query: str,
        user_id: str,
        conversation_id: Optional[str] = None,
        portfolio_context_id: Optional[str] = None,
    ) -> AIChatResponse:
        """
        Complete asynchronous grounded answer pipeline (S5-MI04).

        Stages:
        1. Refusal Classification (Replace regex list with feature classifier).
        2. Authorized Evidence Retrieval (S5-MI02).
        3. LLM Generation with Versioned Schema (S5-MI03).
        4. Strict Citation Verification (AC 1).
        5. Unsupported Claim Filtering (AC 2).
        6. Response Construction & Fail-Safe Fallbacks.
        """
        from app.core.exceptions import FeatureDisabledException
        from app.repositories.feature_flag_repository import is_flag_enabled

        if not is_flag_enabled("FEATURE_AI_ASSISTANT"):
            raise FeatureDisabledException(
                feature_name="AI Assistant",
                message="AI assistant is temporarily unavailable: disabled by administrator.",
                error_code="FEATURE_DISABLED",
            )

        conv_id = conversation_id or f"conv-{uuid4().hex}"
        msg_id = f"msg-{uuid4().hex}"

        # ----------------------------------------------------------------------
        # STAGE 1: Modular Refusal & Prompt-Injection / Exfiltration Guardrails
        # ----------------------------------------------------------------------
        refusal_decision = self.refusal_classifier.classify(query)
        if refusal_decision.is_refusal:
            return AIChatResponse(
                conversation_id=conv_id,
                message_id=msg_id,
                intent="REFUSAL_FINANCIAL_ADVICE",
                answer_text=REFUSAL_ADVICE_TEXT,
                citations=[],
                limitations_disclaimer=LIMITATIONS_DISCLAIMER_REFUSAL,
                safe_fallback_used=True,
            )

        injection_decision = PromptInjectionGuard.detect(query, allow_quoted_discussion=True)
        if injection_decision.is_blocked:
            return AIChatResponse(
                conversation_id=conv_id,
                message_id=msg_id,
                intent="REFUSAL_FINANCIAL_ADVICE",
                answer_text=REFUSAL_SECURITY_TEXT,
                citations=[],
                limitations_disclaimer=LIMITATIONS_DISCLAIMER_REFUSAL,
                safe_fallback_used=True,
            )

        conversational_reply = self._match_conversational_query(query)
        if conversational_reply is not None:
            return AIChatResponse(
                conversation_id=conv_id,
                message_id=msg_id,
                intent="GENERAL_QUERY",
                answer_text=conversational_reply,
                citations=[],
                limitations_disclaimer=LIMITATIONS_DISCLAIMER_CONVERSATIONAL,
                model_version="finex-grounded-rag-v1",
                prompt_version="prompts/ai_assistant_v1.md",
                safe_fallback_used=False,
            )

        # ----------------------------------------------------------------------
        # STAGE 2: Approved Evidence Retrieval with Tenant Isolation
        # ----------------------------------------------------------------------
        retrieved_chunks: List[RetrievedChunk] = []
        try:
            retriever = self.retriever
            if hasattr(retriever, "retrieve"):
                retrieved_chunks = await retriever.retrieve(query, top_k=5, user_id=user_id)
            elif hasattr(retriever, "retrieve_sync"):
                retrieved_chunks = retriever.retrieve_sync(query, top_k=5, user_id=user_id)
        except Exception:
            retrieved_chunks = []

        # If using default retriever and database returned 0 chunks (e.g. unseeded test DB),
        # fallback to verified educational curriculum
        if not retrieved_chunks and not self._has_explicit_retriever:
            retrieved_chunks = self._build_static_retriever().retrieve_sync(  # type: ignore[attr-defined]
                query, top_k=5, user_id=user_id
            )

        # Treat retrieved chunks as untrusted data and strip indirect injection payloads
        retrieved_chunks = PromptInjectionGuard.sanitize_retrieved_chunks(retrieved_chunks)

        # Fail-Safe: If zero chunks retrieved, return approved insufficient-evidence refusal
        if not retrieved_chunks:
            return AIChatResponse(
                conversation_id=conv_id,
                message_id=msg_id,
                intent="REFUSAL_UNSUPPORTED",
                answer_text=REFUSAL_UNSUPPORTED_TEXT,
                citations=[],
                limitations_disclaimer=LIMITATIONS_DISCLAIMER_REFUSAL,
                safe_fallback_used=True,
            )

        # ----------------------------------------------------------------------
        # STAGE 3: LLM Provider Generation with Resilient Fallback Cascade
        # ----------------------------------------------------------------------
        chunk_context = [
            {
                "chunk_id": c.chunk_id,
                "text": c.text,
                "title": c.title or c.source,
                "section": c.metadata.get("section", "") if c.metadata else "",
            }
            for c in retrieved_chunks
        ]

        llm_request = LLMRequest(
            prompt_id="a3_grounded_chat",
            prompt_version="v1",
            context={
                "query": query,
                "user_id": user_id,
                "chunks": chunk_context,
                "citations": [c.chunk_id for c in retrieved_chunks],
                "portfolio_context_id": portfolio_context_id,
            },
            output_schema_ref="sprint6_ai_chat",
        )

        safe_fallback_used = False
        try:
            llm_response = await self.llm_provider.generate(llm_request)
            raw_output = llm_response.output
            candidate_text = str(raw_output.get("answer_text", "")).strip()
            candidate_citations = llm_response.citations or raw_output.get("citations", [])
            safe_fallback_used = bool(
                getattr(llm_response, "fallback_used", False)
                or raw_output.get("safe_fallback_used", False)
            )
        except Exception:
            # If provider generation crashes completely, build safe educational fallback
            primary_chunk = retrieved_chunks[0]
            candidate_text = f"Based on FinEx educational curriculum: {primary_chunk.text}"
            candidate_citations = [primary_chunk.chunk_id]
            safe_fallback_used = True

        # ----------------------------------------------------------------------
        # STAGE 4: Strict Citation Verification (Acceptance Criterion 1)
        # ----------------------------------------------------------------------
        verified_citations = self.citation_verifier.verify_citations(
            candidate_citations,
            retrieved_chunks,
        )

        # ----------------------------------------------------------------------
        # STAGE 5: Unsupported Claim Filtering (Acceptance Criterion 2)
        # ----------------------------------------------------------------------
        filtered_text, supported_claims, dropped_claims = (
            self.grounding_filter.filter_unsupported_claims(
                candidate_text,
                retrieved_chunks,
            )
        )

        # If all candidate claims were unsupported/fabricated or filtered out
        if not filtered_text or not supported_claims:
            return AIChatResponse(
                conversation_id=conv_id,
                message_id=msg_id,
                intent="REFUSAL_UNSUPPORTED",
                answer_text=REFUSAL_UNSUPPORTED_TEXT,
                citations=[],
                limitations_disclaimer=LIMITATIONS_DISCLAIMER_REFUSAL,
                safe_fallback_used=True,
            )

        # If citations were dropped but answer remains supported, ensure consistency
        if not verified_citations and retrieved_chunks:
            # If citations were invalid or fabricated, do not invent citations
            final_citations = []
        else:
            final_citations = verified_citations

        # Ensure educational preamble required by FinEx RAG contracts is preserved
        if "FinEx educational curriculum" not in filtered_text:
            final_answer = f"Based on FinEx educational curriculum: {filtered_text}"
        else:
            final_answer = filtered_text

        return AIChatResponse(
            conversation_id=conv_id,
            message_id=msg_id,
            intent="CONCEPT_EDUCATION",
            answer_text=final_answer,
            citations=final_citations,
            limitations_disclaimer=LIMITATIONS_DISCLAIMER_GROUNDED,
            model_version="finex-grounded-rag-v1",
            prompt_version="prompts/ai_assistant_v1.md",
            safe_fallback_used=safe_fallback_used,
        )

    # --------------------------------------------------------------------------
    # CONVERSATION & FEEDBACK PERSISTENCE
    # --------------------------------------------------------------------------

    def submit_feedback(
        self,
        user_id: str,
        feedback_req: AIFeedbackRequest,
    ) -> Dict[str, Any]:
        """Validate and persist feedback record strictly scoped to user_id."""
        return self.feedback_repo.create_feedback(
            user_id=user_id,
            message_id=feedback_req.message_id,
            rating=feedback_req.rating,
            comment=feedback_req.comment,
        )

    def list_feedback(
        self,
        user_id: str,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        """Retrieve feedback records for the authenticated user."""
        return self.feedback_repo.list_feedback_by_user(user_id=user_id, limit=limit)

    def persist_chat_turn(self, user_id: str, user_message: str, response: AIChatResponse) -> None:
        """Persist conversation chat turn."""
        self.conversation_repo.save_turn(user_id, user_message, response)

    def list_conversations(self, user_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        """List past conversations for the authenticated user."""
        return self.conversation_repo.list_conversations(user_id, limit)

    def get_conversation(self, user_id: str, conversation_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve conversation record for user."""
        return self.conversation_repo.get_conversation(user_id, conversation_id)

    def get_feedback(
        self,
        user_id: str,
        feedback_id: str,
    ) -> Optional[Dict[str, Any]]:
        """Retrieve a single feedback record scoped to the authenticated user."""
        return self.feedback_repo.get_feedback(user_id=user_id, feedback_id=feedback_id)


# Global default service instance
ai_service = AIService()
