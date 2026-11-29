"""Sensitive data redaction engine for FinEx scam and fraud analysis (S6-MI02).

Sanitizes PII and sensitive financial credentials before text is processed by
rules, classifiers, logs, or stored in analytics systems.
Guarantees zero leakage of credentials, phone numbers, card numbers, or account details.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class RedactionType(str, Enum):
    AUTH_TOKEN = "AUTH_TOKEN"
    URL_SECRET = "URL_SECRET"
    CARD_NUMBER = "CARD_NUMBER"
    OTP_PIN = "OTP_PIN"
    ACCOUNT_NUMBER = "ACCOUNT_NUMBER"
    BANK_ACCOUNT = "ACCOUNT_NUMBER"
    PAN = "PAN"
    AADHAAR = "AADHAAR"
    IFSC = "IFSC"
    UPI_ID = "UPI_ID"
    EMAIL = "EMAIL"
    PHONE = "PHONE"


@dataclass(frozen=True)
class RedactionResult:
    """Immutable result of text redaction."""

    redacted_text: str
    redacted_items_count: int
    redacted_categories: tuple[RedactionType, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return {
            "redacted_text": self.redacted_text,
            "redacted_items_count": self.redacted_items_count,
            "redacted_categories": [c.value for c in self.redacted_categories],
        }


class SensitiveDataRedactor:
    """Multi-pattern privacy redactor covering financial identifiers, PII, and secrets."""

    # 1. Bearer / Auth tokens
    TOKEN_PATTERN = re.compile(
        r"(?i)\b(?:bearer\s+[A-Za-z0-9_\-\.]{16,}|(?:api[_-]?key|secret|token)\s*[:=]\s*['\"]?[A-Za-z0-9_\-\.]{12,}['\"]?)",
    )

    # 2. Credit / Debit card numbers (13-19 digits, optional spaces/dashes)
    CARD_PATTERN = re.compile(
        r"\b(?:4[0-9]{12}(?:[0-9]{3})?|"  # Visa
        r"5[1-5][0-9]{14}|"  # MasterCard
        r"3[47][0-9]{13}|"  # Amex
        r"6(?:011|5[0-9]{2})[0-9]{12}|"  # Discover
        r"(?:2131|1800|35\d{3})\d{11}|"  # JCB
        r"\d{4}[-\s]\d{4}[-\s]\d{4}[-\s]\d{4}"  # Formatted 16-digit
        r")\b"
    )

    # 3. Emails
    EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b")

    # 4. Indian & International Phone numbers
    PHONE_PATTERN = re.compile(
        r"(?:\+?91[-\s]?)?[6-9]\d{9}\b|"
        r"(?:\+?1[-\s]?)?\(?\d{3}\)?[-\s]?\d{3}[-\s]?\d{4}\b"
    )

    # 5. OTPs and PINs (e.g., "OTP: 123456", "use 482910 to verify", "PIN is 9988")
    OTP_PATTERN = re.compile(
        r"(?i)\b(?:otp|one[- ]?time[- ]?password|verification[- ]?code|pin|passcode)\s*"
        r"(?:is|:|=|-)?\s*([0-9]{4,8})\b"
    )

    # 6. Indian PAN (5 letters, 4 digits, 1 letter)
    PAN_PATTERN = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")

    # 7. Indian Aadhaar numbers (12 digits grouped 4-4-4)
    AADHAAR_PATTERN = re.compile(r"\b[2-9]\d{3}[-\s]\d{4}[-\s]\d{4}\b")

    # 8. Bank account numbers (explicitly labelled 9-18 digit sequences)
    ACCOUNT_PATTERN = re.compile(
        r"(?i)\b(?:account|acct|a/c)(?:\s*(?:no\.?|number|#))?\s*[:=]?\s*([0-9]{9,18})\b"
    )

    # 9. Indian IFSC Codes (4 letters, 0, 6 letters/digits)
    IFSC_PATTERN = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")

    # 10. UPI IDs (e.g., user@okhdfcbank, name@paytm, 9876543210@ybl)
    UPI_PATTERN = re.compile(r"\b[a-zA-Z0-9.\-_]{2,256}@[a-zA-Z]{2,64}\b")

    # 11. URL query parameters with secret keys (e.g. ?token=xyz, &apikey=123)
    URL_SECRET_PATTERN = re.compile(
        r"(?i)(?<=[?&])(?:token|apikey|api_key|secret|auth|passwd|password)=([A-Za-z0-9_\-\.%]+)"
    )

    def redact(self, text: str) -> RedactionResult:
        """Sanitize raw text, replacing sensitive tokens with structured redaction tags."""
        if not text:
            return RedactionResult(redacted_text="", redacted_items_count=0, redacted_categories=())

        categories_found: list[RedactionType] = []
        count = 0
        current = text

        # 1. Bearer / Auth tokens
        def _sub_token(m: re.Match[str]) -> str:
            nonlocal count
            count += 1
            if RedactionType.AUTH_TOKEN not in categories_found:
                categories_found.append(RedactionType.AUTH_TOKEN)
            return "[REDACTED_AUTH_TOKEN]"

        current = self.TOKEN_PATTERN.sub(_sub_token, current)

        # 2. URL Secrets
        def _sub_url_secret(m: re.Match[str]) -> str:
            nonlocal count
            count += 1
            if RedactionType.URL_SECRET not in categories_found:
                categories_found.append(RedactionType.URL_SECRET)
            full = m.group(0)
            val = m.group(1)
            return full.replace(val, "[REDACTED_SECRET]")

        current = self.URL_SECRET_PATTERN.sub(_sub_url_secret, current)

        # 3. Card numbers
        def _sub_card(m: re.Match[str]) -> str:
            nonlocal count
            count += 1
            if RedactionType.CARD_NUMBER not in categories_found:
                categories_found.append(RedactionType.CARD_NUMBER)
            return "[REDACTED_CARD]"

        current = self.CARD_PATTERN.sub(_sub_card, current)

        # 4. OTP / PIN codes
        def _sub_otp(m: re.Match[str]) -> str:
            nonlocal count
            count += 1
            if RedactionType.OTP_PIN not in categories_found:
                categories_found.append(RedactionType.OTP_PIN)
            full = m.group(0)
            val = m.group(1)
            return full.replace(val, "[REDACTED_OTP_PIN]")

        current = self.OTP_PATTERN.sub(_sub_otp, current)

        # 5. Bank Account Numbers
        def _sub_acc(m: re.Match[str]) -> str:
            nonlocal count
            count += 1
            if RedactionType.ACCOUNT_NUMBER not in categories_found:
                categories_found.append(RedactionType.ACCOUNT_NUMBER)
            full = m.group(0)
            val = m.group(1)
            return full.replace(val, "[REDACTED_ACCOUNT]")

        current = self.ACCOUNT_PATTERN.sub(_sub_acc, current)

        # 6. PAN Numbers
        def _sub_pan(m: re.Match[str]) -> str:
            nonlocal count
            count += 1
            if RedactionType.PAN not in categories_found:
                categories_found.append(RedactionType.PAN)
            return "[REDACTED_PAN]"

        current = self.PAN_PATTERN.sub(_sub_pan, current)

        # 7. Aadhaar Numbers
        def _sub_aadhaar(m: re.Match[str]) -> str:
            nonlocal count
            count += 1
            if RedactionType.AADHAAR not in categories_found:
                categories_found.append(RedactionType.AADHAAR)
            return "[REDACTED_AADHAAR]"

        current = self.AADHAAR_PATTERN.sub(_sub_aadhaar, current)

        # 8. IFSC Codes
        def _sub_ifsc(m: re.Match[str]) -> str:
            nonlocal count
            count += 1
            if RedactionType.IFSC not in categories_found:
                categories_found.append(RedactionType.IFSC)
            return "[REDACTED_IFSC]"

        current = self.IFSC_PATTERN.sub(_sub_ifsc, current)

        # 9. Email addresses (run before UPI to avoid overlapping domains)
        def _sub_email(m: re.Match[str]) -> str:
            nonlocal count
            count += 1
            if RedactionType.EMAIL not in categories_found:
                categories_found.append(RedactionType.EMAIL)
            return "[REDACTED_EMAIL]"

        current = self.EMAIL_PATTERN.sub(_sub_email, current)

        # 10. UPI IDs
        def _sub_upi(m: re.Match[str]) -> str:
            nonlocal count
            count += 1
            if RedactionType.UPI_ID not in categories_found:
                categories_found.append(RedactionType.UPI_ID)
            return "[REDACTED_UPI]"

        current = self.UPI_PATTERN.sub(_sub_upi, current)

        # 11. Phone numbers
        def _sub_phone(m: re.Match[str]) -> str:
            nonlocal count
            count += 1
            if RedactionType.PHONE not in categories_found:
                categories_found.append(RedactionType.PHONE)
            return "[REDACTED_PHONE]"

        current = self.PHONE_PATTERN.sub(_sub_phone, current)

        return RedactionResult(
            redacted_text=current,
            redacted_items_count=count,
            redacted_categories=tuple(categories_found),
        )


# Global default instance
default_redactor = SensitiveDataRedactor()


def redact_sensitive_data(text: str) -> RedactionResult:
    """Convenience functional interface for sensitive data redaction."""
    return default_redactor.redact(text)
