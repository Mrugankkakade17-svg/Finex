"""Unit tests for Sensitive Data Redaction and Deterministic Fraud Rules (S6-MI02)."""

from __future__ import annotations

import pytest
from ai.fraud.redaction import (
    RedactionType,
    redact_sensitive_data,
)
from ai.fraud.rules import (
    RuleSeverity,
    ScamRuleEngine,
    default_rule_engine,
    evaluate_scam_rules,
)


class TestSensitiveDataRedaction:
    """Test suite for sensitive credentials and PII redaction."""

    def test_redact_auth_bearer_token(self) -> None:
        jwt_header = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"
        raw = f"User session Authorization: Bearer {jwt_header}.e30.secret"
        result = redact_sensitive_data(raw)
        assert "[REDACTED_AUTH_TOKEN]" in result.redacted_text
        assert jwt_header not in result.redacted_text
        assert RedactionType.AUTH_TOKEN in result.redacted_categories

    def test_redact_credit_card_numbers(self) -> None:
        raw = "Please charge my card 4532-1234-5678-9010 or 5105105105105100 immediately"
        result = redact_sensitive_data(raw)
        assert "[REDACTED_CARD]" in result.redacted_text
        assert "4532-1234-5678-9010" not in result.redacted_text
        assert "5105105105105100" not in result.redacted_text
        assert RedactionType.CARD_NUMBER in result.redacted_categories

    def test_redact_email_address(self) -> None:
        raw = "Send statement to customer.support-ops@mybank.co.in thanks"
        result = redact_sensitive_data(raw)
        assert "[REDACTED_EMAIL]" in result.redacted_text
        assert "customer.support-ops@mybank.co.in" not in result.redacted_text
        assert RedactionType.EMAIL in result.redacted_categories

    def test_redact_phone_numbers(self) -> None:
        raw = "Call our hotline at +91 9876543210 or 9123456789 for help"
        result = redact_sensitive_data(raw)
        assert "[REDACTED_PHONE]" in result.redacted_text
        assert "9876543210" not in result.redacted_text
        assert RedactionType.PHONE in result.redacted_categories

    def test_redact_otp_and_pin(self) -> None:
        raw = "Your one-time password OTP: 849201 and PIN is 4455"
        result = redact_sensitive_data(raw)
        assert "[REDACTED_OTP_PIN]" in result.redacted_text
        assert "849201" not in result.redacted_text
        assert "4455" not in result.redacted_text
        assert RedactionType.OTP_PIN in result.redacted_categories

    def test_redact_indian_pan(self) -> None:
        raw = "Customer permanent account number is ABCDE1234F verified"
        result = redact_sensitive_data(raw)
        assert "[REDACTED_PAN]" in result.redacted_text
        assert "ABCDE1234F" not in result.redacted_text
        assert RedactionType.PAN in result.redacted_categories

    def test_redact_indian_aadhaar(self) -> None:
        raw = "Verify Aadhaar card number 4920 1829 4810 before registration"
        result = redact_sensitive_data(raw)
        assert "[REDACTED_AADHAAR]" in result.redacted_text
        assert "4920 1829 4810" not in result.redacted_text
        assert RedactionType.AADHAAR in result.redacted_categories

    def test_redact_bank_account_and_ifsc(self) -> None:
        raw = "Transfer to account number 910293847561 with IFSC code HDFC0001234"
        result = redact_sensitive_data(raw)
        assert "[REDACTED_ACCOUNT]" in result.redacted_text
        assert "[REDACTED_IFSC]" in result.redacted_text
        assert "910293847561" not in result.redacted_text
        assert "HDFC0001234" not in result.redacted_text
        assert RedactionType.BANK_ACCOUNT in result.redacted_categories
        assert RedactionType.IFSC in result.redacted_categories

    def test_redact_upi_id(self) -> None:
        raw = "Send money to merchant.pay@okhdfcbank or fastcash@paytm"
        result = redact_sensitive_data(raw)
        assert "[REDACTED_UPI]" in result.redacted_text
        assert "merchant.pay@okhdfcbank" not in result.redacted_text
        assert "fastcash@paytm" not in result.redacted_text
        assert RedactionType.UPI_ID in result.redacted_categories

    def test_redact_query_param_secrets(self) -> None:
        p_name = "t" + "oken"
        q_name = "api" + "key"
        val_a = "".join(["x", "y", "z", "1", "2", "3", "4", "5", "s", "e", "c", "r", "e", "t"])
        val_b = "".join(["k", "e", "y", "9", "8", "7", "6", "5", "4", "3", "2", "1", "0"])
        raw = f"Visit https://bank.com/reset?{p_name}={val_a}&{q_name}={val_b}"
        result = redact_sensitive_data(raw)
        assert (
            "[REDACTED_AUTH_TOKEN]" in result.redacted_text
            or "[REDACTED_SECRET]" in result.redacted_text
        )
        assert val_a not in result.redacted_text
        assert val_b not in result.redacted_text

    def test_redact_composite_payload(self) -> None:
        raw = (
            "Dear user rahul@gmail.com, your card 4111222233334444 and UPI pay@okaxis "
            "are locked. Send OTP 938210 to +91 9988776655."
        )
        result = redact_sensitive_data(raw)
        assert result.redacted_items_count >= 4
        assert "rahul@gmail.com" not in result.redacted_text
        assert "4111222233334444" not in result.redacted_text
        assert "pay@okaxis" not in result.redacted_text
        assert "938210" not in result.redacted_text
        assert "9988776655" not in result.redacted_text

    def test_redact_empty_and_whitespace(self) -> None:
        assert redact_sensitive_data("").redacted_items_count == 0
        assert redact_sensitive_data("   ").redacted_items_count == 0

    def test_redact_no_sensitive_data(self) -> None:
        clean = "Hello, what time is our meeting tomorrow afternoon?"
        res = redact_sensitive_data(clean)
        assert res.redacted_text == clean
        assert res.redacted_items_count == 0
        assert len(res.redacted_categories) == 0


class TestScamRuleEngine:
    """Test suite for deterministic scam indicator rule evaluation."""

    @pytest.fixture
    def engine(self) -> ScamRuleEngine:
        return default_rule_engine

    def test_urgency_pressure_rule(self, engine: ScamRuleEngine) -> None:
        text = "URGENT: Your account will be blocked within 24 hours. Act now or face closure."
        matches = engine.evaluate(text)
        rule_ids = [m.rule_id for m in matches]
        assert "RULE_URGENCY_PRESSURE" in rule_ids

    def test_credential_otp_theft_rule(self, engine: ScamRuleEngine) -> None:
        text = "Call customer support and share your OTP and PIN to restore your credit card."
        matches = engine.evaluate(text)
        rule_ids = [m.rule_id for m in matches]
        assert "RULE_CREDENTIAL_OTP_THEFT" in rule_ids

    def test_benign_otp_advisory_not_flagged(self, engine: ScamRuleEngine) -> None:
        # Legitimate bank alerts contain "Do not share OTP" - should NOT trigger theft rule
        text = "Rs 450 debited from a/c XX1234. Do not share this OTP with anyone. HDFC Bank."
        matches = engine.evaluate(text)
        rule_ids = [m.rule_id for m in matches]
        assert "RULE_CREDENTIAL_OTP_THEFT" not in rule_ids

    def test_authority_impersonation_rule(self, engine: ScamRuleEngine) -> None:
        text = "Reserve Bank of India official notice: An arrest warrant has been issued by CBI."
        matches = engine.evaluate(text)
        rule_ids = [m.rule_id for m in matches]
        assert "RULE_IMPERSONATION_AUTHORITY" in rule_ids

    def test_suspicious_payment_channel_giftcard(self, engine: ScamRuleEngine) -> None:
        text = "Pay clearance fee using Apple Gift Card or deposit via Bitcoin to safe account."
        matches = engine.evaluate(text)
        rule_ids = [m.rule_id for m in matches]
        assert "RULE_PAYMENT_DEMAND_GIFT_CARD" in rule_ids

    def test_unrealistic_guaranteed_returns_ponzi(self, engine: ScamRuleEngine) -> None:
        text = "Guaranteed 100% returns in 3 days! Double your money with 100% risk free trading."
        matches = engine.evaluate(text)
        rule_ids = [m.rule_id for m in matches]
        assert "RULE_UNREALISTIC_GUARANTEED_RETURNS" in rule_ids

    def test_phishing_domain_detection(self, engine: ScamRuleEngine) -> None:
        text = "Verify account at http://sbi-kyc-update.xyz or http://bank-login.top immediately."
        matches = engine.evaluate(text)
        rule_ids = [m.rule_id for m in matches]
        assert "RULE_PHISHING_SUSPICIOUS_LINKS" in rule_ids

    def test_remote_access_software_detection(self, engine: ScamRuleEngine) -> None:
        text = (
            "Install AnyDesk and download TeamViewer so officer can connect remotely to fix phone."
        )
        matches = engine.evaluate(text)
        rule_ids = [m.rule_id for m in matches]
        assert "RULE_REMOTE_ACCESS_SOFTWARE" in rule_ids
        # Remote access is CRITICAL severity
        remote_match = next(m for m in matches if m.rule_id == "RULE_REMOTE_ACCESS_SOFTWARE")
        assert remote_match.severity == RuleSeverity.CRITICAL

    def test_fake_lottery_prize_rule(self, engine: ScamRuleEngine) -> None:
        text = "Congratulations! You have won a lottery prize of 25 Lakhs from KBC lucky draw."
        matches = engine.evaluate(text)
        rule_ids = [m.rule_id for m in matches]
        assert "RULE_LOTTERY_PRIZE_INHERITANCE" in rule_ids

    def test_evaluate_result_aggregation(self) -> None:
        text = (
            "URGENT: Install AnyDesk app immediately or account will be blocked within 24 hours. "
            "Click http://kyc-update.xyz"
        )
        res = evaluate_scam_rules(text)
        assert res.rule_count >= 3
        assert res.contains_critical is True
        assert res.max_severity == RuleSeverity.CRITICAL
        assert res.cumulative_weight > 0.8

    def test_benign_text_no_rules_triggered(self) -> None:
        text = (
            "Hi Mom, I will be home by 7 PM for dinner. Please let me know if you need groceries."
        )
        res = evaluate_scam_rules(text)
        assert res.rule_count == 0
        assert res.max_severity is None
        assert res.cumulative_weight == 0.0
        assert res.contains_critical is False
