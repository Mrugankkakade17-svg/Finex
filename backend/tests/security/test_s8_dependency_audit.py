"""S8-MR01: Contract tests for the current captured dependency audit."""

from __future__ import annotations

import json
from pathlib import Path

REPORT_PATH = Path(__file__).parent / "pip_audit_report.json"


def _load_report() -> dict:
    assert REPORT_PATH.exists(), (
        f"pip-audit report not found at {REPORT_PATH}. "
        "Run: cd backend && pip-audit --format json -r requirements.txt "
        "-o tests/security/pip_audit_report.json"
    )
    return json.loads(REPORT_PATH.read_text(encoding="utf-8"))


def test_pip_audit_report_fixture_exists_and_is_valid() -> None:
    """The captured pip-audit JSON report must be present and parseable."""
    report = _load_report()
    assert "dependencies" in report, (
        "Unexpected pip-audit JSON schema: missing 'dependencies' key. "
        f"Top-level keys found: {list(report.keys())}"
    )


def test_captured_report_has_no_known_vulnerabilities() -> None:
    """The checked-in report must reflect the zero-finding remediation result."""
    report = _load_report()
    findings = [
        f"{dep.get('name', 'unknown')}=={dep.get('version', 'unknown')}: "
        f"{vuln.get('id', 'unknown')}"
        for dep in report.get("dependencies", [])
        for vuln in dep.get("vulns", [])
    ]
    assert not findings, "Captured pip-audit report has findings:\n" + "\n".join(findings)


def test_total_vulnerability_count_is_documented() -> None:
    """Print the scanned-package total and enforce the zero-finding gate."""
    report = _load_report()
    total_vulns = sum(len(dep.get("vulns", [])) for dep in report.get("dependencies", []))
    total_deps = len(report.get("dependencies", []))
    print(
        f"\nS8-MR01 pip-audit summary: "
        f"{total_deps} dependencies scanned, {total_vulns} vulnerabilities found."
    )
    assert total_deps > 0
    assert total_vulns == 0
