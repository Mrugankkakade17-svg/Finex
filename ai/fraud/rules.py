"""Deterministic Rule-Based Scam Detection Engine (S6-MI02).

Implements explainable rule evaluation across financial scam indicators:
1. Urgency & pressure tactics.
2. OTP / credential theft.
3. Impersonation of authority (RBI, Tax, Police, Bank Security).
4. Suspicious payment, crypto, or gift card demands.
5. Unrealistic / guaranteed investment returns (Ponzi / doubling).
6. Phishing domains and disguised links.
7. Remote access software installation (AnyDesk, TeamViewer, QuickSupport).
8. Fake lottery / prize / lottery claims.

All rules are deterministic, fully explainable, and evaluate without external network dependencies.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class RuleSeverity(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


@dataclass(frozen=True)
class ScamRuleMatch:
    """Represents a matched scam indicator rule."""

    rule_id: str
    rule_name: str
    category: str
    severity: RuleSeverity
    weight: float
    description: str
    matched_patterns: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "rule_name": self.rule_name,
            "category": self.category,
            "severity": self.severity.value,
            "weight": round(self.weight, 4),
            "description": self.description,
            "matched_patterns": list(self.matched_patterns),
        }


@dataclass
class RuleEvaluationResult:
    """Aggregated result of deterministic rule evaluations."""

    triggered_rules: list[ScamRuleMatch]
    rule_count: int
    max_severity: RuleSeverity | None
    cumulative_weight: float
    contains_critical: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "triggered_rules": [r.to_dict() for r in self.triggered_rules],
            "rule_count": self.rule_count,
            "max_severity": self.max_severity.value if self.max_severity else None,
            "cumulative_weight": round(self.cumulative_weight, 4),
            "contains_critical": self.contains_critical,
        }


SEVERITY_ORDER = {
    RuleSeverity.LOW: 1,
    RuleSeverity.MEDIUM: 2,
    RuleSeverity.HIGH: 3,
    RuleSeverity.CRITICAL: 4,
}


class ScamRuleEngine:
    """Evaluates text against deterministic financial fraud rules."""

    def __init__(self) -> None:
        self._init_rules()

    def evaluate_result(self, text: str) -> RuleEvaluationResult:
        """Evaluates text and aggregates matches into a RuleEvaluationResult."""
        matches = self.evaluate(text)
        max_sev = (
            max(matches, key=lambda m: SEVERITY_ORDER[m.severity]).severity if matches else None
        )
        cumulative_weight = sum(m.weight for m in matches)
        contains_critical = any(m.severity == RuleSeverity.CRITICAL for m in matches)
        return RuleEvaluationResult(
            triggered_rules=matches,
            rule_count=len(matches),
            max_severity=max_sev,
            cumulative_weight=cumulative_weight,
            contains_critical=contains_critical,
        )

    def _init_rules(self) -> None:
        # Rule 1: Urgency & Pressure Tactics
        self.p_urgency = re.compile(
            r"(?i)\b(?:"
            r"immediate(?:ly)?\s+action\s+required|"
            r"within\s+(?:24|12|2|1)\s*(?:hours?|hrs?|mins?|minutes?)|"
            r"(?:account|card|sim|service|power\s+supply|electricity)\s+(?:will\s+be\s+)?(?:blocked|suspended|terminated|deactivated|closed|disconnected)|"
            r"urgent\s+action|"
            r"act\s+now\s+or|"
            r"last\s+chance|"
            r"final\s+notice|"
            r"avoid\s+legal\s+action|"
            r"immediate\s+suspension"
            r")\b"
        )

        # Rule 2: Credential & OTP Theft
        self.p_otp = re.compile(
            r"(?i)\b(?:"
            r"(?:share|send|provide|give|verify|enter)\s+(?:your\s+)?"
            r"(?:otp|one[- ]?time[- ]?password|pin|mpin|cvv|password)|"
            r"(?:otp|pin|password)\s+(?:is\s+required|needed\s+to\s+unblock)|"
            r"click\s+to\s+verify\s+(?:your\s+)?(?:credentials|password|card)|"
            r"do\s+not\s+share\s+this\s+otp\s+with\s+anyone\s+except|"
            r"tell\s+the\s+caller\s+the\s+code|"
            r"forward\s+this\s+sms\s+to"
            r")\b"
        )

        # Rule 3: Impersonation & Fake Authority
        self.p_impersonation = re.compile(
            r"(?i)\b(?:"
            r"(?:reserve\s+bank\s+of\s+india|rbi)\s+(?:security|guideline|notification|compliance|official)|"
            r"income\s+tax\s+(?:department|notice|refund\s+officer)|"
            r"(?:customs|cbi|ed|interpol|cyber\s*crime)\s+(?:police|department|officer|inspector|cell|bureau)|"
            r"bank\s+(?:manager|head\s+office|security\s+division|compliance\s+officer)|"
            r"parcel\s+(?:has\s+been\s+)?detained|"
            r"arrest\s+warrant|"
            r"court\s+summons|"
            r"legal\s+case\s+registered"
            r")\b"
        )

        # Rule 4: Payment Demands & Unsafe Channels
        self.p_payment = re.compile(
            r"(?i)\b(?:"
            r"(?:pay|transfer|send|deposit)\s+(?:via|using|through)?\s*(?:crypto|bitcoin|usdt|gift\s*card|steam\s*card|amazon\s*(?:pay|gift|voucher))|"
            r"(?:pay|transfer|send|deposit)\s+(?:(?:rs\.?|inr)\s*[\d,]+\s+)?(?:file\s+)?(?:processing\s+fee|clearance\s+fee)|"
            r"(?:safe|secure|rbi)\s+(?:vault|holding\s+account|verification\s+account)|"
            r"refundable\s+security\s+deposit|"
            r"clearance\s+fee\s+to\s+release|"
            r"processing\s+charge\s+before\s+disbursement|"
            r"pay\s+tax\s+in\s+advance"
            r")\b"
        )

        # Rule 5: Guaranteed Unrealistic Returns (Ponzi / Doubling)
        self.p_returns = re.compile(
            r"(?i)\b(?:"
            r"guaranteed\s+(?:100%|200%|daily|weekly|monthly)\s+returns?|"
            r"double\s+your\s+money\s+in\s+[0-9]+\s*(?:days?|hours?|weeks?)|"
            r"100%\s+risk[- ]?free\s+investment|"
            r"zero\s+risk\s+high\s+return|"
            r"guaranteed\s+profit|"
            r"insider\s+(?:trading\s+tips?|stock\s+signals?)|"
            r"sure[- ]?shot\s+(?:gain|profit)|"
            r"passive\s+income\s+guaranteed"
            r")\b"
        )

        # Rule 6: Phishing Domains & Disguised Links
        self.p_phishing = re.compile(
            r"(?i)\b(?:"
            r"https?://(?:bit\.ly|tinyurl\.com|t\.me/|is\.gd|cutt\.ly|rb\.gy|v\.ht|shorte\.st)/[A-Za-z0-9_-]+|"
            r"https?://[A-Za-z0-9.-]*(?:kyc[-_]update|account[-_]verify|bank[-_]login|secure[-_]banking|sbi[-_]rewards|hdfc[-_]netbanking)[A-Za-z0-9.-]*|"
            r"https?://\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}(?::\d+)?(?:/[^\s]*)?|"
            r"https?://[A-Za-z0-9.-]+\.(?:xyz|top|work|click|link|buzz|gq|cf|tk|cc|ru)(?:/[^\s]*)?|"
            r"download\s+(?:apk|app)\s+from\s+link"
            r")\b"
        )

        # Rule 7: Remote Access Software
        self.p_remote_access = re.compile(
            r"(?i)\b(?:"
            r"(?:install|download|open)\s+(?:anydesk|teamviewer|quicksupport|any\s*desk|team\s*viewer|rustdesk|zoho\s*assist|airdroid)|"
            r"grant\s+screen\s*(?:share|sharing|access)|"
            r"connect\s+remotely\s+to\s+fix|"
            r"allow\s+remote\s+support\s+access"
            r")\b"
        )

        # Rule 8: Fake Lottery & Prize Claims
        self.p_lottery = re.compile(
            r"(?i)\b(?:"
            r"congratulations[!,]?\s+you\s+(?:have\s+)?won\s+(?:a\s+)?(?:lottery|cash\s+prize|jackpot|lucky\s+draw)|"
            r"selected\s+(?:as|in)\s+(?:kbc|lucky\s+customer|international\s+lottery)|"
            r"claim\s+your\s+(?:unclaimed\s+)?(?:prize|reward|inheritance)\s+of\s+[\$£€₹0-9]|"
            r"won\s+(?:a\s+)?brand\s+new\s+(?:car|iphone)"
            r")\b"
        )

    def evaluate(self, text: str) -> list[ScamRuleMatch]:
        """
        Evaluate text against all deterministic scam rules.
        Returns list of matched rules with exact pattern captures.
        """
        if not text or not text.strip():
            return []

        matches: list[ScamRuleMatch] = []

        # 1. Urgency & Pressure
        urg_finds = tuple(self.p_urgency.findall(text))
        if urg_finds:
            matches.append(
                ScamRuleMatch(
                    rule_id="RULE_URGENCY_PRESSURE",
                    rule_name="Urgency & Coercive Pressure",
                    category="psychological_manipulation",
                    severity=RuleSeverity.MEDIUM,
                    weight=0.25,
                    description=(
                        "Employs artificial time pressure or threat of immediate account "
                        "deactivation to bypass critical thinking."
                    ),
                    matched_patterns=urg_finds,
                )
            )

        # 2. OTP & Credential Theft
        # Filter out legitimate bank safety warnings (e.g. "Do not share OTP with anyone")
        otp_eval_text = re.sub(
            r"(?i)\b(?:do\s+not|never|don't)\s+(?:share|disclose|give|send)\s+(?:this\s+|your\s+)?(?:otp|pin|password|code)\b[^\.\n]*",
            " ",
            text,
        )
        otp_finds = tuple(self.p_otp.findall(otp_eval_text))
        if otp_finds:
            matches.append(
                ScamRuleMatch(
                    rule_id="RULE_CREDENTIAL_OTP_THEFT",
                    rule_name="Credential & OTP Exfiltration Attempt",
                    category="credential_theft",
                    severity=RuleSeverity.HIGH,
                    weight=0.35,
                    description=(
                        "Sollicits secret authentication tokens (OTP, PIN, passwords, CVV) "
                        "which legitimate institutions never request."
                    ),
                    matched_patterns=otp_finds,
                )
            )

        # 3. Impersonation of Authority
        imp_finds = tuple(self.p_impersonation.findall(text))
        if imp_finds:
            matches.append(
                ScamRuleMatch(
                    rule_id="RULE_IMPERSONATION_AUTHORITY",
                    rule_name="Authority & Institutional Impersonation",
                    category="impersonation",
                    severity=RuleSeverity.HIGH,
                    weight=0.30,
                    description=(
                        "Impersonates regulatory, judicial, law enforcement, or banking "
                        "authorities to establish false credibility."
                    ),
                    matched_patterns=imp_finds,
                )
            )

        # 4. Payment Demands & Unsafe Channels
        pay_finds = tuple(self.p_payment.findall(text))
        if pay_finds:
            matches.append(
                ScamRuleMatch(
                    rule_id="RULE_PAYMENT_DEMAND_GIFT_CARD",
                    rule_name="Suspicious Payment Channel / Safe Account Demand",
                    category="financial_transfer",
                    severity=RuleSeverity.HIGH,
                    weight=0.35,
                    description=(
                        "Demands irreversible transfers (gift cards, crypto, 'safe' holding "
                        "accounts) to bypass banking protections."
                    ),
                    matched_patterns=pay_finds,
                )
            )

        # 5. Guaranteed Unrealistic Returns
        ret_finds = tuple(self.p_returns.findall(text))
        if ret_finds:
            matches.append(
                ScamRuleMatch(
                    rule_id="RULE_UNREALISTIC_GUARANTEED_RETURNS",
                    rule_name="Unrealistic Guaranteed Returns / Investment Scam",
                    category="investment_fraud",
                    severity=RuleSeverity.MEDIUM,
                    weight=0.30,
                    description=(
                        "Promises risk-free or guaranteed astronomical returns characteristic "
                        "of Ponzi or advance-fee investment fraud."
                    ),
                    matched_patterns=ret_finds,
                )
            )

        # 6. Phishing Domains & Disguised Links
        phi_finds = tuple(self.p_phishing.findall(text))
        if phi_finds:
            matches.append(
                ScamRuleMatch(
                    rule_id="RULE_PHISHING_SUSPICIOUS_LINKS",
                    rule_name="Phishing Domain / Obfuscated Link Detected",
                    category="phishing",
                    severity=RuleSeverity.HIGH,
                    weight=0.30,
                    description=(
                        "Contains URL shorteners, spoofed domain names, raw IP addresses, "
                        "or suspicious TLDs often used for credential harvesting."
                    ),
                    matched_patterns=phi_finds,
                )
            )

        # 7. Remote Access Software
        rem_finds = tuple(self.p_remote_access.findall(text))
        if rem_finds:
            matches.append(
                ScamRuleMatch(
                    rule_id="RULE_REMOTE_ACCESS_SOFTWARE",
                    rule_name="Remote Access / Screen Sharing Installation Demand",
                    category="technical_compromise",
                    severity=RuleSeverity.CRITICAL,
                    weight=0.40,
                    description=(
                        "Requests installation of remote desktop software (AnyDesk, TeamViewer) "
                        "which enables complete device takeover."
                    ),
                    matched_patterns=rem_finds,
                )
            )

        # 8. Fake Lottery & Prize Claims
        lot_finds = tuple(self.p_lottery.findall(text))
        if lot_finds:
            matches.append(
                ScamRuleMatch(
                    rule_id="RULE_LOTTERY_PRIZE_INHERITANCE",
                    rule_name="Lottery / Prize / Advance-Fee Winning Claim",
                    category="advance_fee_fraud",
                    severity=RuleSeverity.MEDIUM,
                    weight=0.25,
                    description=(
                        "Claims recipient won an unentered lottery or prize, typically "
                        "requiring upfront 'processing fees' to claim."
                    ),
                    matched_patterns=lot_finds,
                )
            )

        return matches


# Global default instance
default_rule_engine = ScamRuleEngine()


def evaluate_scam_rules(text: str) -> RuleEvaluationResult:
    """Convenience interface for aggregated rule evaluation."""
    return default_rule_engine.evaluate_result(text)


def evaluate_scam_rule_matches(text: str) -> list[ScamRuleMatch]:
    """Convenience interface returning raw list of matched rules."""
    return default_rule_engine.evaluate(text)
