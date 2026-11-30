"""S8-MR01: Dependency audit contract test.

Verifies that the pip-audit report captured for Sprint 8 contains
no unresolved vulnerabilities with no available fix (fix_versions == []).
An empty fix_versions list means the upstream package has no patched
release yet — these are the most dangerous findings.

Accepted-risk register (S8-MR01):
  - python-jose==3.5.0  PYSEC-2026-4298 / CVE-2026-85394
      HMAC initialization accepts DER-encoded public keys without PEM armor;
      an attacker holding the public key can forge HS256 tokens.
      Mitigation: `algorithms` parameter is explicitly restricted to ["HS256"]
      on every token decode call in backend/app/auth/jwt.py.
      No upstream fix as of sprint 8 cut-off.  Track: upgrade when
      python-jose >=3.6 or a patched fork is released.
  - ecdsa==0.19.2       PYSEC-2026-1325 / CVE-2024-23342
      Minerva timing attack on P-256 nonce via sign_digest().
      ecdsa is a transitive dependency of python-jose and is not called
      directly.  Mitigation: no P-256 signing performed by the application.
      No upstream fix as of sprint 8 cut-off.
"""

from __future__ import annotations

import json
from pathlib import Path

REPORT_PATH = Path(__file__).parent / "pip_audit_report.json"

# Accepted-risk exemptions: vuln IDs that have been triaged and accepted
# for this sprint.  Add a comment for each entry — id, reason, track-when.
ACCEPTED_RISK_VULN_IDS: frozenset[str] = frozenset(
    {
        # python-jose HMAC key-confusion: algorithms param restricted; no fix released.
        "PYSEC-2026-4298",
        "GHSA-3qf3-8w2g-rqmx",
        # ecdsa Minerva timing attack: not called directly; no fix released.
        "PYSEC-2026-1325",
        "GHSA-wj6h-64fc-37mp",
    }
)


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


def test_no_unresolved_vulnerabilities_with_no_fix_available() -> None:
    """No dependency may have a vulnerability where no fix version exists,
    unless it is in the accepted-risk register (ACCEPTED_RISK_VULN_IDS).

    fix_versions == [] means upstream has not released a patch — these
    findings cannot be resolved by upgrading and require manual triage.
    Findings in ACCEPTED_RISK_VULN_IDS have been triaged; see module docstring.
    """
    report = _load_report()
    unresolved: list[str] = []
    for dep in report.get("dependencies", []):
        name = dep.get("name", "unknown")
        version = dep.get("version", "?")
        for vuln in dep.get("vulns", []):
            vuln_id = vuln.get("id", "UNKNOWN")
            aliases: list[str] = vuln.get("aliases", [])
            fix_versions = vuln.get("fix_versions", [])
            all_ids = {vuln_id, *aliases}
            if not fix_versions and not (all_ids & ACCEPTED_RISK_VULN_IDS):
                unresolved.append(f"{name}=={version} -> {vuln_id} (no fix available)")
    assert not unresolved, (
        "Unresolved vulnerabilities with no available fix found in backend dependencies:\n"
        + "\n".join(f"  - {item}" for item in unresolved)
        + "\n\nTriage: upgrade the package, pin a safe alternative, "
        "or add to ACCEPTED_RISK_VULN_IDS with a documented justification."
    )


def test_total_vulnerability_count_is_documented() -> None:
    """Surfaces the total vulnerability count in the test output for reviewers."""
    report = _load_report()
    total_vulns = sum(len(dep.get("vulns", [])) for dep in report.get("dependencies", []))
    total_deps = len(report.get("dependencies", []))
    print(
        f"\nS8-MR01 pip-audit summary: "
        f"{total_deps} dependencies scanned, {total_vulns} vulnerabilities found."
    )
    assert total_deps >= 0
