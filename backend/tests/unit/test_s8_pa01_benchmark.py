from __future__ import annotations

import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from s8_pa01_benchmark import Sample, _parse_args, _request_once, _targets, percentile, summarize


def test_percentile_uses_nearest_rank_and_handles_empty_samples() -> None:
    assert percentile([9.0, 1.0, 5.0, 3.0], 0.50) == 3.0
    assert percentile([9.0, 1.0, 5.0, 3.0], 0.95) == 9.0
    assert percentile([], 0.95) is None


@pytest.mark.parametrize("fraction", [0, -0.1, 1.01])
def test_percentile_rejects_fraction_out_of_range(fraction: float) -> None:
    with pytest.raises(ValueError, match="fraction"):
        percentile([1.0], fraction)


def test_summary_reports_status_failures_and_throughput() -> None:
    result = summarize(
        [
            Sample(elapsed_ms=10.0, status_code=200),
            Sample(elapsed_ms=20.0, status_code=503),
            Sample(elapsed_ms=30.0, status_code=None, error_type="TimeoutError"),
        ],
        elapsed_seconds=2.0,
    )

    assert result["requests"] == 3
    assert result["successful_requests"] == 1
    assert result["failed_requests"] == 2
    assert result["error_rate"] == pytest.approx(2 / 3)
    assert result["requests_per_second"] == 1.5
    assert result["latency_ms"]["p50"] == 20.0
    assert result["latency_ms"]["p95"] == 30.0
    assert result["status_counts"] == {"200": 1, "503": 1, "connection_error": 1}
    assert result["error_types"] == {"TimeoutError": 1}


def test_targets_skip_authenticated_analytics_without_credentials() -> None:
    targets, skipped = _targets(None, None)

    assert [target.name for target in targets] == [
        "market_instrument_search",
        "market_calendar_nse",
        "suitability_target_allocation",
    ]
    assert skipped[0]["name"] == "portfolio_analytics"


def test_targets_add_analytics_credentials_only_as_authorization_header() -> None:
    secret = "test-only-secret"
    targets, skipped = _targets("portfolio/one", secret)

    assert skipped == []
    analytics = targets[-1]
    assert analytics.name == "portfolio_analytics"
    assert analytics.path.endswith("portfolio%2Fone/analytics")
    assert analytics.headers["Authorization"] == f"Bearer {secret}"


@pytest.mark.parametrize(
    "base_url",
    ["http://127.0.0.1:8000", "http://localhost:8000", "http://[::1]:8000"],
)
def test_authenticated_analytics_allows_http_loopback(
    monkeypatch: pytest.MonkeyPatch, base_url: str
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "s8_pa01_benchmark.py",
            "--base-url",
            base_url,
            "--portfolio-id",
            "portfolio-1",
            "--bearer-token",
            "test-token",
        ],
    )

    assert _parse_args().base_url == base_url


@pytest.mark.parametrize("base_url", ["http://example.com:8000", "http://192.168.1.10:8000"])
def test_authenticated_analytics_rejects_http_non_loopback(
    monkeypatch: pytest.MonkeyPatch, base_url: str, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "s8_pa01_benchmark.py",
            "--base-url",
            base_url,
            "--portfolio-id",
            "portfolio-1",
            "--bearer-token",
            "test-token",
        ],
    )

    with pytest.raises(SystemExit, match="2"):
        _parse_args()

    assert "must use HTTPS" in capsys.readouterr().err


def test_authenticated_analytics_allows_https_non_loopback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "s8_pa01_benchmark.py",
            "--base-url",
            "https://api.example.com",
            "--portfolio-id",
            "portfolio-1",
            "--bearer-token",
            "test-token",
        ],
    )

    assert _parse_args().base_url == "https://api.example.com"


def test_unauthenticated_benchmark_allows_http_non_loopback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        ["s8_pa01_benchmark.py", "--base-url", "http://api.example.com"],
    )

    assert _parse_args().base_url == "http://api.example.com"


def test_authenticated_request_does_not_forward_authorization_on_redirect() -> None:
    forwarded_authorization: list[str | None] = []

    class CaptureHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            forwarded_authorization.append(self.headers.get("Authorization"))
            self.send_response(200)
            self.end_headers()

        def log_message(self, _format: str, *args: object) -> None:
            return

    target_server = ThreadingHTTPServer(("127.0.0.1", 0), CaptureHandler)

    class RedirectHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{target_server.server_port}/capture")
            self.end_headers()

        def log_message(self, _format: str, *args: object) -> None:
            return

    redirect_server = ThreadingHTTPServer(("127.0.0.1", 0), RedirectHandler)
    target_thread = threading.Thread(target=target_server.serve_forever, daemon=True)
    redirect_thread = threading.Thread(target=redirect_server.serve_forever, daemon=True)
    target_thread.start()
    redirect_thread.start()
    try:
        sample = _request_once(
            f"http://127.0.0.1:{redirect_server.server_port}/redirect",
            {"Authorization": "Bearer redirect-test-token"},
            timeout_seconds=2,
        )
    finally:
        redirect_server.shutdown()
        target_server.shutdown()
        redirect_server.server_close()
        target_server.server_close()
        redirect_thread.join(timeout=2)
        target_thread.join(timeout=2)

    assert sample.status_code == 302
    assert forwarded_authorization == []
