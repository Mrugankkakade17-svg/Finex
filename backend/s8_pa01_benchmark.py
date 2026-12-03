"""Bounded load and latency probe for S8-PA01 market and analytics routes.

Run from the repository root with ``python backend/s8_pa01_benchmark.py``.
The benchmark records observations only; it does not invent or enforce an SLA.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import ipaddress
import json
import math
import os
import platform
import threading
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


@dataclass(frozen=True)
class Target:
    name: str
    path: str
    headers: dict[str, str]


@dataclass(frozen=True)
class Sample:
    elapsed_ms: float
    status_code: int | None
    error_type: str | None = None


class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def percentile(values: list[float], fraction: float) -> float | None:
    """Return a nearest-rank percentile, or ``None`` when there are no samples."""
    if not values:
        return None
    if not 0 < fraction <= 1:
        raise ValueError("fraction must be greater than 0 and at most 1")
    ordered = sorted(values)
    return ordered[math.ceil(fraction * len(ordered)) - 1]


def summarize(samples: list[Sample], elapsed_seconds: float) -> dict[str, Any]:
    latencies = [sample.elapsed_ms for sample in samples]
    status_counts = Counter(
        str(sample.status_code) if sample.status_code is not None else "connection_error"
        for sample in samples
    )
    error_counts = Counter(sample.error_type for sample in samples if sample.error_type is not None)
    failures = sum(
        sample.error_type is not None
        or sample.status_code is None
        or not 200 <= sample.status_code < 300
        for sample in samples
    )
    return {
        "requests": len(samples),
        "successful_requests": len(samples) - failures,
        "failed_requests": failures,
        "error_rate": failures / len(samples) if samples else None,
        "requests_per_second": len(samples) / elapsed_seconds if elapsed_seconds > 0 else None,
        "elapsed_seconds": round(elapsed_seconds, 3),
        "latency_ms": {
            "min": round(min(latencies), 3) if latencies else None,
            "mean": round(sum(latencies) / len(latencies), 3) if latencies else None,
            "p50": round(percentile(latencies, 0.50), 3) if latencies else None,
            "p95": round(percentile(latencies, 0.95), 3) if latencies else None,
            "p99": round(percentile(latencies, 0.99), 3) if latencies else None,
            "max": round(max(latencies), 3) if latencies else None,
        },
        "status_counts": dict(sorted(status_counts.items())),
        "error_types": dict(sorted(error_counts.items())),
    }


def _request_once(url: str, headers: dict[str, str], timeout_seconds: float) -> Sample:
    request = Request(url, headers=headers, method="GET")
    opener = build_opener(_NoRedirectHandler)
    start = time.perf_counter()
    try:
        with opener.open(request, timeout=timeout_seconds) as response:
            while response.read(64 * 1024):
                pass
            status_code = response.status
        return Sample((time.perf_counter() - start) * 1000, status_code)
    except HTTPError as error:
        error.close()
        return Sample((time.perf_counter() - start) * 1000, error.code)
    except (TimeoutError, URLError, OSError) as error:
        return Sample((time.perf_counter() - start) * 1000, None, type(error).__name__)


def _run_target(
    base_url: str,
    target: Target,
    *,
    duration_seconds: float,
    concurrency: int,
    max_requests: int,
    warmup_requests: int,
    timeout_seconds: float,
) -> dict[str, Any]:
    url = f"{base_url.rstrip('/')}{target.path}"
    warmup = [_request_once(url, target.headers, timeout_seconds) for _ in range(warmup_requests)]
    deadline = time.perf_counter() + duration_seconds
    samples: list[Sample] = []
    issue_lock = threading.Lock()
    issued = 0

    def worker() -> list[Sample]:
        nonlocal issued
        worker_samples = []
        while time.perf_counter() < deadline:
            with issue_lock:
                if issued >= max_requests:
                    break
                issued += 1
            worker_samples.append(_request_once(url, target.headers, timeout_seconds))
        return worker_samples

    started = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as executor:
        for worker_samples in executor.map(lambda _: worker(), range(concurrency)):
            samples.extend(worker_samples)
    elapsed = time.perf_counter() - started

    warmup_status_counts = Counter(
        str(sample.status_code) if sample.status_code is not None else "connection_error"
        for sample in warmup
    )
    return {
        "name": target.name,
        "method": "GET",
        "path": target.path,
        "warmup_status_counts": dict(sorted(warmup_status_counts.items())),
        **summarize(samples, elapsed),
    }


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return parsed


def _positive_float(value: str) -> float:
    parsed = float(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return parsed


def _is_loopback_host(host: str | None) -> bool:
    if host is None:
        return False
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        default=os.getenv("FINEX_BENCHMARK_BASE_URL", "http://127.0.0.1:8000"),
        help="API origin (default: FINEX_BENCHMARK_BASE_URL or loopback)",
    )
    parser.add_argument("--duration-seconds", type=_positive_float, default=10.0)
    parser.add_argument("--concurrency", type=_positive_int, default=4)
    parser.add_argument("--max-requests-per-route", type=_positive_int, default=200)
    parser.add_argument("--warmup-requests", type=int, default=2)
    parser.add_argument("--timeout-seconds", type=_positive_float, default=10.0)
    parser.add_argument(
        "--portfolio-id",
        default=os.getenv("FINEX_BENCHMARK_PORTFOLIO_ID"),
        help="Existing portfolio ID for the authenticated analytics route",
    )
    parser.add_argument(
        "--bearer-token",
        default=os.getenv("FINEX_BENCHMARK_BEARER_TOKEN"),
        help="Bearer token (or set FINEX_BENCHMARK_BEARER_TOKEN); never written to output",
    )
    parser.add_argument("--output", type=Path, help="Optional path for a JSON measurement report")
    args = parser.parse_args()

    if args.duration_seconds > 300:
        parser.error("--duration-seconds cannot exceed 300")
    if args.concurrency > 64:
        parser.error("--concurrency cannot exceed 64")
    if args.max_requests_per_route > 250:
        parser.error("--max-requests-per-route cannot exceed 250")
    if args.warmup_requests < 0 or args.warmup_requests > 20:
        parser.error("--warmup-requests must be between 0 and 20")
    parsed_url = urlsplit(args.base_url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
        parser.error("--base-url must be an absolute http or https URL")
    if parsed_url.username or parsed_url.password or parsed_url.query or parsed_url.fragment:
        parser.error("--base-url cannot contain credentials, a query, or a fragment")
    if args.portfolio_id and not args.bearer_token:
        parser.error("--portfolio-id requires --bearer-token")
    if args.bearer_token and not args.portfolio_id:
        parser.error("--bearer-token requires --portfolio-id")
    if (
        args.bearer_token
        and parsed_url.scheme == "http"
        and not _is_loopback_host(parsed_url.hostname)
    ):
        parser.error("--base-url must use HTTPS when sending a bearer token to a non-loopback host")
    return args


def _targets(
    portfolio_id: str | None, bearer_token: str | None
) -> tuple[list[Target], list[dict[str, str]]]:
    search_query = urlencode({"query": "AAPL", "exchange": "NASDAQ", "limit": 20})
    targets = [
        Target(
            name="market_instrument_search",
            path=f"/api/v1/market/instruments?{search_query}",
            headers={},
        ),
        Target(name="market_calendar_nse", path="/api/v1/market/calendar/NSE", headers={}),
        Target(
            name="suitability_target_allocation",
            path="/api/v1/suitability/allocation/CONSERVATIVE",
            headers={},
        ),
    ]
    skipped: list[dict[str, str]] = []
    if portfolio_id and bearer_token:
        targets.append(
            Target(
                name="portfolio_analytics",
                path=f"/api/v1/portfolios/{quote(portfolio_id, safe='')}/analytics",
                headers={"Authorization": f"Bearer {bearer_token}"},
            )
        )
    else:
        skipped.append(
            {
                "name": "portfolio_analytics",
                "reason": (
                    "Set FINEX_BENCHMARK_PORTFOLIO_ID and "
                    "FINEX_BENCHMARK_BEARER_TOKEN to include this authenticated route."
                ),
            }
        )
    return targets, skipped


def run_benchmark(args: argparse.Namespace) -> dict[str, Any]:
    targets, skipped = _targets(args.portfolio_id, args.bearer_token)
    results = [
        _run_target(
            args.base_url,
            target,
            duration_seconds=args.duration_seconds,
            concurrency=args.concurrency,
            max_requests=args.max_requests_per_route,
            warmup_requests=args.warmup_requests,
            timeout_seconds=args.timeout_seconds,
        )
        for target in targets
    ]
    return {
        "task": "S8-PA01",
        "measured_at_utc": datetime.now(timezone.utc).isoformat(),
        "base_url": args.base_url.rstrip("/"),
        "runtime_environment": {
            "python": platform.python_version(),
            "os": platform.system(),
            "os_release": platform.release(),
            "machine": platform.machine(),
        },
        "configuration": {
            "duration_seconds_per_route": args.duration_seconds,
            "concurrency_per_route": args.concurrency,
            "max_requests_per_route": args.max_requests_per_route,
            "warmup_requests_per_route": args.warmup_requests,
            "timeout_seconds": args.timeout_seconds,
        },
        "target_policy": (
            "Observational measurements only; no latency or throughput SLA was supplied."
        ),
        "results": results,
        "skipped": skipped,
    }


def main() -> int:
    args = _parse_args()
    report = run_benchmark(args)
    rendered = json.dumps(report, indent=2, sort_keys=True)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    failed_targets = any(
        result["requests"] > 0 and result["failed_requests"] == result["requests"]
        for result in report["results"]
    )
    return 1 if failed_targets else 0


if __name__ == "__main__":
    raise SystemExit(main())
