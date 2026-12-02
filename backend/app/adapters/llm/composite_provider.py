"""
composite_provider.py

Resilient Composite LLM Provider implementing the five-tier fallback cascade:
1. Primary: Local Ollama (llama3.2:1b)
2. Secondary: Free Hosted Fallback #1 - Google Gemini (gemini-3.8-flash)
3. Tertiary: Free Hosted Fallback #2 - Groq (openai/gpt-oss-120b)
4. Quaternary: Free Hosted Fallback #3 - Cloudflare Workers AI (@cf/google/gemma-3-12b-it)
5. Quinary: 100% Offline Deterministic Fallback (Guaranteed Safe, Zero External Network Calls)

Guarantees: Provider outage, rate limits (HTTP 429), timeouts, auth errors, or schema
failures still return a safe, validated answer, never an unhandled exception.
Task: S5-MI03 (Multi-Hosted Free-Tier Cascade)
Owner: Mitali (@mitali2701)
"""

from __future__ import annotations

import logging
import re
from typing import Any

from app.adapters.llm.cloudflare_adapter import CloudflareLLMAdapter
from app.adapters.llm.deterministic_adapter import DeterministicFallbackAdapter
from app.adapters.llm.exceptions import LLMProviderError
from app.adapters.llm.groq_adapter import GroqLLMAdapter
from app.adapters.llm.hosted_adapter import HostedLLMAdapter
from app.adapters.llm.ollama_adapter import OllamaLLMAdapter
from app.adapters.llm.schema_validator import redact_credential_assignments
from app.ports.llm_provider import LLMProvider, LLMRequest, LLMResponse
from app.repositories.feature_flag_repository import is_flag_enabled

logger = logging.getLogger(__name__)


class CompositeLLMProvider(LLMProvider):
    """
    Composite LLM provider implementing the 5-tier resilient cascade:
    1. Primary: Local Ollama
    2. Hosted Tier 1: Google Gemini API (gemini-3.8-flash)
    3. Hosted Tier 2: Groq REST API (openai/gpt-oss-120b)
    4. Hosted Tier 3: Cloudflare Workers AI (@cf/google/gemma-3-12b-it)
    5. Final Fallback: 100% Offline Deterministic Educational Fallback

    Concurrency note:
    `last_provider_used`, `last_provider_name`, and `last_fallback_reason` represent
    the operational outcome of the most recently finished `generate()` call. In
    multi-threaded or high-concurrency async environments where a single provider
    singleton is shared across concurrent tasks, these attributes reflect the latest
    completed request execution.
    """

    def __init__(
        self,
        primary_provider: LLMProvider | None = None,
        gemini_provider: LLMProvider | None = None,
        groq_provider: LLMProvider | None = None,
        cloudflare_provider: LLMProvider | None = None,
        deterministic_fallback: LLMProvider | None = None,
        hosted_provider: LLMProvider | None = None,  # Backward compatibility alias
        enable_primary: bool = True,
        enable_gemini: bool = True,
        enable_groq: bool = True,
        enable_cloudflare: bool = True,
        enable_hosted: bool = True,  # Backward compatibility alias
        force_fallback: bool = False,
    ) -> None:
        self.primary_provider = primary_provider or OllamaLLMAdapter()

        # Resolve Gemini / legacy hosted provider
        self.gemini_provider = gemini_provider or hosted_provider or HostedLLMAdapter()
        self.hosted_provider = self.gemini_provider

        # If explicit custom test mocks were passed for 3-tier cascade, preserve that topology
        self.groq_provider: LLMProvider | None
        if groq_provider is not None:
            self.groq_provider = groq_provider
        elif primary_provider is None and hosted_provider is None and gemini_provider is None:
            self.groq_provider = GroqLLMAdapter()
        else:
            self.groq_provider = None
            logger.warning(
                "Groq provider omitted from cascade because custom primary/hosted providers "
                "were passed without an explicit groq_provider (backward-compatible 3-tier mode)."
            )

        self.cloudflare_provider: LLMProvider | None
        if cloudflare_provider is not None:
            self.cloudflare_provider = cloudflare_provider
        elif primary_provider is None and hosted_provider is None and gemini_provider is None:
            self.cloudflare_provider = CloudflareLLMAdapter()
        else:
            self.cloudflare_provider = None
            logger.warning(
                "Cloudflare provider omitted from cascade because custom primary/hosted providers "
                "were passed without an explicit cloudflare_provider "
                "(backward-compatible 3-tier mode)."
            )

        self.deterministic_fallback = deterministic_fallback or DeterministicFallbackAdapter()

        self.enable_primary = enable_primary
        self.enable_gemini = enable_gemini and enable_hosted
        self.enable_hosted = self.enable_gemini
        self.enable_groq = enable_groq
        self.enable_cloudflare = enable_cloudflare
        self.force_fallback = force_fallback

        self.last_provider_used: str = "none"
        self.last_provider_name: str = "none"
        self.last_fallback_reason: str | None = None

        def _get_model(provider: Any) -> str:
            if provider is None:
                return "disabled"
            return str(getattr(provider, "model", getattr(provider, "model_name", "unknown")))

        # Safe operational startup visibility: logs configured models without secrets
        logger.info(
            "CompositeLLMProvider initialized: primary_model=%s, gemini_model=%s, "
            "groq_model=%s, cloudflare_model=%s, deterministic_model=%s",
            _get_model(self.primary_provider),
            _get_model(self.gemini_provider),
            _get_model(self.groq_provider),
            _get_model(self.cloudflare_provider),
            _get_model(self.deterministic_fallback),
        )

    @staticmethod
    def _sanitize_fallback_reason(exc: Exception | str) -> str:
        """
        Sanitize error messages to ensure API tokens, authorization headers,
        PII, and raw prompt/response payloads never leak into logs or telemetry.
        """
        msg = str(exc)
        # Redact Authorization header, x-goog-api-key, Bearer, and JWT tokens
        msg = re.sub(
            r"(?i)authorization:\s*(?:bearer\s+)?[^\s]+",
            "Authorization: [REDACTED]",
            msg,
        )
        msg = re.sub(
            r"(?i)x-goog-api-key:\s*[^\s]+",
            "x-goog-api-key: [REDACTED]",
            msg,
        )
        msg = redact_credential_assignments(msg)
        msg = re.sub(r"(?i)\bbearer\s+[A-Za-z0-9_\-\.]+", "[REDACTED_BEARER_TOKEN]", msg)
        msg = re.sub(
            r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}",
            "[REDACTED_JWT]",
            msg,
        )
        # Redact Google Gemini, Groq, and generic sk- API keys
        msg = re.sub(r"AIza[0-9A-Za-z_\-]{20,}", "[REDACTED_GEMINI_KEY]", msg)
        msg = re.sub(r"gsk_[0-9A-Za-z_]{16,}", "[REDACTED_GROQ_KEY]", msg)
        msg = re.sub(r"\bsk-[A-Za-z0-9_\-]{16,}", "[REDACTED_API_KEY]", msg)
        # Redact emails, PAN, Aadhaar, and phone numbers
        msg = re.sub(r"[\w\.-]+@[\w\.-]+\.\w+", "[REDACTED_EMAIL]", msg)
        msg = re.sub(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", "[REDACTED_PAN]", msg)
        msg = re.sub(r"\b[2-9]\d{3}[-\s]\d{4}[-\s]\d{4}\b", "[REDACTED_AADHAAR]", msg)
        msg = re.sub(
            r"(?:\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}",
            "[REDACTED_PHONE]",
            msg,
        )
        # Redact prompt, payload, query, response, or context echoes in exception strings
        msg = re.sub(
            r"(?i)\b(?:prompt|payload|response|query|context)\s*[:=]\s*[\s\S]+",
            "[REDACTED_PAYLOAD]",
            msg,
        )
        # Prevent prompt/response body echo by truncating excessively long error strings
        if len(msg) > 200:
            msg = msg[:197] + "..."
        return msg

    @classmethod
    def _create_sanitized_exc_info(
        cls, exc: Exception, clean_msg: str
    ) -> tuple[type, Exception, Any]:
        """
        Build an exc_info 3-tuple preserving the original exception class name
        and stack traceback frames, but with the sanitized message so raw secrets,
        tokens, headers, or PII never appear in formatted traceback logs.
        """
        orig_type = type(exc)
        tb = exc.__traceback__
        try:
            SanitizedClass = type(
                orig_type.__name__,
                (orig_type,),
                {
                    "__str__": lambda self: clean_msg,
                    "__repr__": lambda self: f"{orig_type.__name__}({clean_msg!r})",
                    "__module__": getattr(orig_type, "__module__", "builtins"),
                    "__init__": lambda self, *args, **kwargs: Exception.__init__(self, clean_msg),
                },
            )
            sanitized_instance = SanitizedClass()
            sanitized_instance.__suppress_context__ = True
            sanitized_instance.__cause__ = None
            sanitized_instance.__context__ = None
            sanitized_instance = sanitized_instance.with_traceback(tb)
            return (SanitizedClass, sanitized_instance, tb)
        except Exception:
            fallback_exc = RuntimeError(f"{orig_type.__name__}: {clean_msg}")
            fallback_exc.__suppress_context__ = True
            fallback_exc.__cause__ = None
            fallback_exc.__context__ = None
            fallback_exc = fallback_exc.with_traceback(tb)
            return (RuntimeError, fallback_exc, tb)

    async def generate(self, request: LLMRequest) -> LLMResponse:
        """
        Execute generation through the 5-stage resilient cascade.
        Under no circumstances does a provider outage crash or raise an unhandled error;
        it is guaranteed to return a validated, safe response.
        Enforces operational kill switches for global AI and individual providers.
        """
        # Global AI kill switch
        if not is_flag_enabled("FEATURE_AI_ASSISTANT"):
            logger.warning("CompositeLLMProvider blocked: FEATURE_AI_ASSISTANT is disabled.")
            self.last_provider_used = "none"
            self.last_provider_name = "none"
            self.last_fallback_reason = "Global AI assistant disabled by operational kill switch"
            raise LLMProviderError("Global AI assistant is disabled by operational kill switch.")

        if self.force_fallback:
            if not is_flag_enabled("FEATURE_PROVIDER_DETERMINISTIC"):
                logger.error(
                    "force_fallback active but FEATURE_PROVIDER_DETERMINISTIC is disabled."
                )
                self.last_provider_used = "none"
                self.last_provider_name = "none"
                self.last_fallback_reason = "Deterministic fallback provider disabled"
                raise LLMProviderError(
                    "Deterministic fallback provider is disabled by operational kill switch."
                )
            logger.info("force_fallback active; dispatching directly to deterministic fallback")
            self.last_provider_used = "deterministic_fallback"
            self.last_provider_name = "deterministic"
            return await self.deterministic_fallback.generate(request)

        # Stage 1: Try Primary Provider (Ollama)
        if (
            self.enable_primary
            and is_flag_enabled("FEATURE_PROVIDER_OLLAMA")
            and self.primary_provider is not None
        ):
            try:
                response = await self.primary_provider.generate(request)
                self.last_provider_used = "primary_ollama"
                self.last_provider_name = "ollama"
                self.last_fallback_reason = None
                return response
            except LLMProviderError as exc:
                clean_msg = self._sanitize_fallback_reason(exc)
                self.last_fallback_reason = f"Primary Ollama failed: {clean_msg}"
                logger.warning(
                    "Primary LLM provider failed (%s); cascading to Gemini hosted fallback...",
                    clean_msg,
                )
            except Exception as exc:
                clean_msg = self._sanitize_fallback_reason(exc)
                sanitized_exc_info = self._create_sanitized_exc_info(exc, clean_msg)
                self.last_fallback_reason = (
                    f"Primary Ollama unexpected error: {type(exc).__name__}: {clean_msg}"
                )
                logger.error(
                    "Unexpected error in primary Ollama provider (%s); "
                    "cascading to Gemini hosted fallback...",
                    clean_msg,
                    exc_info=sanitized_exc_info,
                )
        elif not is_flag_enabled("FEATURE_PROVIDER_OLLAMA"):
            logger.info("Primary Ollama provider skipped: FEATURE_PROVIDER_OLLAMA is disabled.")

        # Stage 2: Try Hosted Tier 1 (Google Gemini: gemini-3.8-flash)
        if (
            self.enable_gemini
            and is_flag_enabled("FEATURE_PROVIDER_GEMINI")
            and self.gemini_provider is not None
        ):
            try:
                response = await self.gemini_provider.generate(request)
                self.last_provider_used = "hosted_fallback"
                self.last_provider_name = "gemini"
                self.last_fallback_reason = None
                return response
            except LLMProviderError as exc:
                clean_msg = self._sanitize_fallback_reason(exc)
                self.last_fallback_reason = f"Gemini hosted failed: {clean_msg}"
                logger.warning(
                    "Gemini hosted provider failed (%s); cascading to Groq hosted fallback...",
                    clean_msg,
                )
            except Exception as exc:
                clean_msg = self._sanitize_fallback_reason(exc)
                sanitized_exc_info = self._create_sanitized_exc_info(exc, clean_msg)
                self.last_fallback_reason = (
                    f"Gemini hosted unexpected error: {type(exc).__name__}: {clean_msg}"
                )
                logger.error(
                    "Unexpected error in Gemini hosted provider (%s); "
                    "cascading to Groq hosted fallback...",
                    clean_msg,
                    exc_info=sanitized_exc_info,
                )
        elif not is_flag_enabled("FEATURE_PROVIDER_GEMINI"):
            logger.info("Gemini hosted provider skipped: FEATURE_PROVIDER_GEMINI is disabled.")

        # Stage 3: Try Hosted Tier 2 (Groq: openai/gpt-oss-120b)
        if (
            self.enable_groq
            and is_flag_enabled("FEATURE_PROVIDER_GROQ")
            and self.groq_provider is not None
        ):
            try:
                response = await self.groq_provider.generate(request)
                self.last_provider_used = "groq_hosted"
                self.last_provider_name = "groq"
                self.last_fallback_reason = None
                return response
            except LLMProviderError as exc:
                clean_msg = self._sanitize_fallback_reason(exc)
                self.last_fallback_reason = f"Groq hosted failed: {clean_msg}"
                logger.warning(
                    "Groq hosted provider failed (%s); "
                    "cascading to Cloudflare Workers AI fallback...",
                    clean_msg,
                )
            except Exception as exc:
                clean_msg = self._sanitize_fallback_reason(exc)
                sanitized_exc_info = self._create_sanitized_exc_info(exc, clean_msg)
                self.last_fallback_reason = (
                    f"Groq hosted unexpected error: {type(exc).__name__}: {clean_msg}"
                )
                logger.error(
                    "Unexpected error in Groq hosted provider (%s); "
                    "cascading to Cloudflare Workers AI fallback...",
                    clean_msg,
                    exc_info=sanitized_exc_info,
                )
        elif not is_flag_enabled("FEATURE_PROVIDER_GROQ"):
            logger.info("Groq hosted provider skipped: FEATURE_PROVIDER_GROQ is disabled.")

        # Stage 4: Try Hosted Tier 3 (Cloudflare Workers AI: @cf/google/gemma-3-12b-it)
        if (
            self.enable_cloudflare
            and is_flag_enabled("FEATURE_PROVIDER_CLOUDFLARE")
            and self.cloudflare_provider is not None
        ):
            try:
                response = await self.cloudflare_provider.generate(request)
                self.last_provider_used = "cloudflare_hosted"
                self.last_provider_name = "cloudflare"
                self.last_fallback_reason = None
                return response
            except LLMProviderError as exc:
                clean_msg = self._sanitize_fallback_reason(exc)
                self.last_fallback_reason = f"Cloudflare hosted failed: {clean_msg}"
                logger.warning(
                    "Cloudflare hosted provider failed (%s); "
                    "cascading to safe deterministic fallback...",
                    clean_msg,
                )
            except Exception as exc:
                clean_msg = self._sanitize_fallback_reason(exc)
                sanitized_exc_info = self._create_sanitized_exc_info(exc, clean_msg)
                self.last_fallback_reason = (
                    f"Cloudflare hosted unexpected error: {type(exc).__name__}: {clean_msg}"
                )
                logger.error(
                    "Unexpected error in Cloudflare hosted provider (%s); "
                    "cascading to safe deterministic fallback...",
                    clean_msg,
                    exc_info=sanitized_exc_info,
                )
        elif not is_flag_enabled("FEATURE_PROVIDER_CLOUDFLARE"):
            logger.info(
                "Cloudflare hosted provider skipped: FEATURE_PROVIDER_CLOUDFLARE is disabled."
            )

        # Stage 5: Final Safe Deterministic Fallback (Guaranteed Safe, Offline)
        if is_flag_enabled("FEATURE_PROVIDER_DETERMINISTIC"):
            logger.info("Executing safe deterministic fallback for request '%s'", request.prompt_id)
            self.last_provider_used = "deterministic_fallback"
            self.last_provider_name = "deterministic"
            return await self.deterministic_fallback.generate(request)

        # All eligible providers disabled!
        logger.error("All LLM providers and fallbacks are disabled by operational kill switches.")
        self.last_provider_used = "none"
        self.last_provider_name = "none"
        self.last_fallback_reason = "All providers disabled by operational kill switches"
        raise LLMProviderError(
            "All LLM providers and fallbacks are disabled by operational kill switches."
        )

    async def is_quota_available(self) -> bool:
        """
        Check overall provider availability across all cascade stages.
        Returns True if primary or any hosted tier has quota, or offline fallback is ready.
        Enforces operational kill switches.
        """
        if not is_flag_enabled("FEATURE_AI_ASSISTANT"):
            return False

        if self.force_fallback:
            if is_flag_enabled("FEATURE_PROVIDER_DETERMINISTIC"):
                return await self.deterministic_fallback.is_quota_available()
            return False

        if (
            self.enable_primary
            and is_flag_enabled("FEATURE_PROVIDER_OLLAMA")
            and self.primary_provider is not None
        ):
            if await self.primary_provider.is_quota_available():
                return True

        if (
            self.enable_gemini
            and is_flag_enabled("FEATURE_PROVIDER_GEMINI")
            and self.gemini_provider is not None
        ):
            if await self.gemini_provider.is_quota_available():
                return True

        if (
            self.enable_groq
            and is_flag_enabled("FEATURE_PROVIDER_GROQ")
            and self.groq_provider is not None
        ):
            if await self.groq_provider.is_quota_available():
                return True

        if (
            self.enable_cloudflare
            and is_flag_enabled("FEATURE_PROVIDER_CLOUDFLARE")
            and self.cloudflare_provider is not None
        ):
            if await self.cloudflare_provider.is_quota_available():
                return True

        if is_flag_enabled("FEATURE_PROVIDER_DETERMINISTIC"):
            return await self.deterministic_fallback.is_quota_available()

        return False

    async def health_status(self) -> dict[str, Any]:
        """Diagnostic health report for ops hardening and telemetry across all tiers."""
        ollama_ok = (
            await self.primary_provider.is_quota_available() if self.primary_provider else False
        )
        gemini_ok = (
            await self.gemini_provider.is_quota_available() if self.gemini_provider else False
        )
        groq_ok = await self.groq_provider.is_quota_available() if self.groq_provider else False
        cloudflare_ok = (
            await self.cloudflare_provider.is_quota_available()
            if self.cloudflare_provider
            else False
        )
        deterministic_ok = await self.deterministic_fallback.is_quota_available()

        return {
            "primary_ollama_available": ollama_ok,
            "hosted_fallback_available": gemini_ok,
            "gemini_available": gemini_ok,
            "groq_available": groq_ok,
            "cloudflare_available": cloudflare_ok,
            "deterministic_fallback_available": deterministic_ok,
            "last_provider_used": self.last_provider_used,
            "last_provider_name": self.last_provider_name,
            "last_fallback_reason": self.last_fallback_reason,
        }
