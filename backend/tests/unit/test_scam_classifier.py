"""Unit tests for Deterministic Scam Classifier (S6-MI02)."""

from __future__ import annotations

import socket

from ai.fraud.classifier import ScamClassifier, ScamClassifierResult


class TestScamClassifier:
    """Test suite for offline n-gram intent classifier."""

    def setup_method(self) -> None:
        self.classifier = ScamClassifier()

    def test_predict_scam_urgency_and_kyc(self) -> None:
        text = (
            "Your account suspended due to kyc expired. "
            "Update kyc immediately or blocked within 24 hours."
        )
        res = self.classifier.predict(text)
        assert isinstance(res, ScamClassifierResult)
        assert res.is_scam is True
        assert res.scam_probability >= 0.70
        assert res.confidence >= 0.70
        assert res.status == "ACTIVE"
        assert len(res.top_features) > 0

    def test_predict_scam_ponzi_returns(self) -> None:
        text = (
            "Guaranteed return of 10% daily profit! "
            "Double your investment with risk free crypto pump."
        )
        res = self.classifier.predict(text)
        assert res.is_scam is True
        assert res.scam_probability >= 0.80
        top_names = [f["feature"] for f in res.top_features]
        assert any("guaranteed" in f or "double your investment" in f for f in top_names)

    def test_predict_scam_remote_access(self) -> None:
        text = "Customer care requires you to install anydesk or teamviewer to release funds."
        res = self.classifier.predict(text)
        assert res.is_scam is True
        assert res.scam_probability >= 0.75

    def test_predict_benign_bank_alert(self) -> None:
        text = (
            "Rs 25,000.00 credited to your a/c XX8910 on 29-Nov-2026. "
            "Available balance is Rs 95,000.00."
        )
        res = self.classifier.predict(text)
        assert res.is_scam is False
        assert res.scam_probability < 0.20
        assert res.confidence >= 0.70

    def test_predict_benign_personal_chat(self) -> None:
        text = (
            "Hey Priya, how are you? Are we still having lunch tomorrow after the project review?"
        )
        res = self.classifier.predict(text)
        assert res.is_scam is False
        assert res.scam_probability < 0.20

    def test_empty_and_whitespace_input(self) -> None:
        empty_res = self.classifier.predict("")
        assert empty_res.is_scam is False
        assert empty_res.scam_probability == 0.0
        assert empty_res.status == "DEGRADED"

        ws_res = self.classifier.predict("   \n\t  ")
        assert ws_res.is_scam is False
        assert ws_res.scam_probability == 0.0
        assert ws_res.status == "DEGRADED"

    def test_boundary_values(self) -> None:
        # Check bounded values across multiple distinct texts
        samples = [
            "Normal greeting",
            "URGENT: account suspended share otp anydesk double your money guaranteed return",
            "Flight booking confirmed with airline",
            "Click link to verify password and CVV immediately",
        ]
        for s in samples:
            res = self.classifier.predict(s)
            assert 0.0 <= res.scam_probability <= 1.0
            assert 0.50 <= res.confidence <= 1.0

    def test_zero_network_socket_calls(self) -> None:
        """Verify classifier executes 100% locally with zero socket connections."""
        real_connect = socket.socket.connect

        def guarded_connect(*args, **kwargs):
            raise RuntimeError("Network socket attempted during offline classifier evaluation!")

        socket.socket.connect = guarded_connect
        try:
            for _ in range(50):
                self.classifier.predict(
                    "Urgent: your account blocked within 24 hours. Share OTP and enter password."
                )
        finally:
            socket.socket.connect = real_connect

    def test_feature_attribution_structure(self) -> None:
        text = "Double your money and earn 50000 daily with guaranteed profit."
        res = self.classifier.predict(text)
        for feat in res.top_features:
            assert "feature" in feat
            assert "weight" in feat
            assert "contribution" in feat
            assert feat["contribution"] != 0.0
