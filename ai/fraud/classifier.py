"""Deterministic, offline scam intent classifier for FinEx S6-MI02.

Zero network socket dependencies.
Evaluates n-gram scam indicator features and benign counter-signals
using calibrated logistic scoring to output deterministic scam probability
and confidence scores with full feature attribution.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

MODEL_NAME = "finex-scam-classifier-v1"
MODEL_VERSION = "1.0.0"

# Calibrated feature weights for scam intent indicators (positive = scam indicator)
SCAM_FEATURE_WEIGHTS: dict[str, float] = {
    # Urgent threats & account suspension
    "account suspended": 2.8,
    "account blocked": 2.7,
    "suspended within": 2.5,
    "blocked within": 2.5,
    "immediate action": 2.2,
    "urgent action": 2.2,
    "act now": 1.8,
    "unauthorized transaction": 2.0,
    "unauthorized debit": 2.1,
    "compromised": 1.9,
    "security alert": 1.6,
    "kyc expired": 2.6,
    "update kyc": 2.4,
    "kyc suspended": 2.8,
    "verify kyc": 2.3,
    "service terminated": 2.4,
    # Credential & OTP harvesting
    "share otp": 3.5,
    "send otp": 3.4,
    "enter otp": 2.5,
    "provide otp": 3.2,
    "share pin": 3.5,
    "send pin": 3.4,
    "card number and cvv": 3.6,
    "enter your password": 3.0,
    "verify your password": 3.0,
    "one time password": 1.5,
    "secret code": 2.2,
    "do not share": -0.8,  # Legitimate banks often say "Do not share OTP"
    # Unrealistic financial returns / Ponzi schemes
    "guaranteed return": 3.2,
    "guaranteed returns": 3.2,
    "guaranteed profit": 3.2,
    "double your money": 3.5,
    "double your investment": 3.5,
    "100% safe": 2.2,
    "risk free": 2.4,
    "daily return": 2.8,
    "daily profit": 2.8,
    "crypto pump": 3.0,
    "insider trading tip": 3.2,
    "wealth secret": 2.6,
    "earn 50000 daily": 3.4,
    "make money online fast": 3.1,
    # Impersonation & legal intimidation
    "income tax department": 2.8,
    "tax refund approved": 3.2,
    "claim tax refund": 3.2,
    "arrest warrant": 3.5,
    "police department": 2.6,
    "cbi investigation": 3.4,
    "cbi inspector": 3.4,
    "customs alert": 3.0,
    "parcel detained": 3.0,
    "illegal contraband": 3.2,
    "rbi notice": 2.8,
    "customs clearance fee": 3.4,
    "to pay fine": 2.8,
    "disconnected": 2.5,
    "unpaid bill": 2.5,
    "pre-approved": 2.2,
    "processing fee": 3.0,
    # Remote access tools
    "anydesk": 3.8,
    "teamviewer": 3.8,
    "quicksupport": 3.8,
    "rustdesk": 3.5,
    "install app to receive": 3.2,
    "download apk": 3.2,
    # Lottery, rewards & prizes
    "congratulations you won": 3.4,
    "you have won": 3.0,
    "lottery prize": 3.5,
    "lucky winner": 3.2,
    "claim your prize": 3.3,
    "claim cash reward": 3.0,
    "unclaimed funds": 2.9,
    # Advance fee & gift cards
    "processing fee to release": 3.3,
    "release funds": 2.5,
    "apple gift card": 3.5,
    "google play card": 3.5,
    "steam gift card": 3.4,
    "pay via gift card": 3.8,
    # Phishing link prompts
    "click link to verify": 3.0,
    "click here to update": 2.8,
    "login to restore": 2.7,
    "link below immediately": 2.6,
}

# Calibrated benign signals (negative = non-scam, reduces probability)
BENIGN_FEATURE_WEIGHTS: dict[str, float] = {
    "credited to your a/c": -2.5,
    "debited by rs": -2.2,
    "available balance is": -2.2,
    "available balance:": -2.2,
    "statement for the month": -2.5,
    "monthly statement": -2.0,
    "flight booking confirmed": -3.0,
    "order delivered": -2.5,
    "order confirmed": -2.2,
    "tracking id": -1.8,
    "hotel reservation": -2.8,
    "thank you for shopping": -2.2,
    "appointment scheduled": -2.6,
    "doctor appointment": -2.6,
    "meeting at": -2.0,
    "lunch tomorrow": -2.5,
    "dinner tonight": -2.5,
    "how are you": -2.2,
    "happy birthday": -2.8,
    "see you soon": -2.2,
    "project review": -1.8,
    "pull request": -2.0,
    "github notification": -2.0,
}

BASE_LOGIT_BIAS = -1.6  # Corresponds to baseline ~16.8% benign prior


@dataclass
class TopFeature:
    feature: str
    weight: float
    contribution: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "feature": self.feature,
            "weight": round(self.weight, 4),
            "contribution": round(self.contribution, 4),
        }


@dataclass
class ScamClassifierResult:
    is_scam: bool
    scam_probability: float
    confidence: float
    model_name: str
    model_version: str
    top_features: list[dict[str, Any]] = field(default_factory=list)
    status: str = "ACTIVE"

    def to_dict(self) -> dict[str, Any]:
        return {
            "is_scam": self.is_scam,
            "scam_probability": round(self.scam_probability, 4),
            "confidence": round(self.confidence, 4),
            "model_name": self.model_name,
            "model_version": self.model_version,
            "top_features": self.top_features,
            "status": self.status,
        }


class ScamClassifier:
    """Deterministic, offline scam classifier."""

    def __init__(
        self,
        model_name: str = MODEL_NAME,
        model_version: str = MODEL_VERSION,
        bias: float = BASE_LOGIT_BIAS,
        threshold: float = 0.50,
    ) -> None:
        self.model_name = model_name
        self.model_version = model_version
        self.bias = bias
        self.threshold = threshold

    def _normalize(self, text: str) -> str:
        """Lowercases and cleans whitespace."""
        clean = re.sub(r"[\s\t\r\n]+", " ", text.lower().strip())
        return clean

    def predict(self, text: str) -> ScamClassifierResult:
        """Predicts scam probability offline using calibrated n-gram logits."""
        if not text or not text.strip():
            return ScamClassifierResult(
                is_scam=False,
                scam_probability=0.0,
                confidence=0.99,
                model_name=self.model_name,
                model_version=self.model_version,
                top_features=[],
                status="DEGRADED",
            )

        normalized = self._normalize(text)
        logit = self.bias
        matched_features: list[TopFeature] = []

        # Check scam indicator features
        for phrase, weight in SCAM_FEATURE_WEIGHTS.items():
            if phrase in normalized:
                # Count occurrences (max capped at 3 to prevent repetition distortion)
                count = min(3, normalized.count(phrase))
                contrib = weight * count
                logit += contrib
                matched_features.append(
                    TopFeature(feature=phrase, weight=weight, contribution=contrib)
                )

        # Check benign features
        for phrase, weight in BENIGN_FEATURE_WEIGHTS.items():
            if phrase in normalized:
                count = min(3, normalized.count(phrase))
                contrib = weight * count
                logit += contrib
                matched_features.append(
                    TopFeature(feature=phrase, weight=weight, contribution=contrib)
                )

        # Calibrated Sigmoid
        # Bound logit to [-15.0, 15.0] to prevent math overflow
        bounded_logit = max(-15.0, min(15.0, logit))
        probability = 1.0 / (1.0 + math.exp(-bounded_logit))

        is_scam = probability >= self.threshold

        # Confidence: distance from decision threshold 0.5, calibrated between 0.50 and 0.99
        distance = abs(probability - self.threshold)
        confidence = min(0.99, max(0.50, 0.50 + distance))

        # Sort top features by absolute contribution descending
        matched_features.sort(key=lambda f: abs(f.contribution), reverse=True)
        top_feature_dicts = [f.to_dict() for f in matched_features[:5]]

        return ScamClassifierResult(
            is_scam=is_scam,
            scam_probability=probability,
            confidence=confidence,
            model_name=self.model_name,
            model_version=self.model_version,
            top_features=top_feature_dicts,
            status="ACTIVE",
        )
