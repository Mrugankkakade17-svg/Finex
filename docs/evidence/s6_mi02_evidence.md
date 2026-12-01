# S6-MI02 Evidence Document: Scam Analyser (Rules + Classifier + Redaction + False-Positive Feedback)

## 1. Task Identity & Traceability

- **Repository:** `Mrugankkakade17-svg/Finex`
- **Issue:** #88 (`[Sprint 6] [S6-MI02] Scam analyser: rules plus classifier, redaction, false-positive feedback`)
- **Task Code:** `S6-MI02`
- **Feature Branch:** `feature/s6-mi02`
- **Target Branch:** `dev`
- **Author / Assignee:** Mitali (`@mitali2701`)
- **Secondary Reviewer:** Payal (`@payalmude14-star`)
- **Prerequisite Task:** S5-MI05 (`Issue #78 / PR #144`) — Confirmed MERGED into `dev` at commit `efd7cd505122e56882357e7721f57f9c4cab3678`.
- **Downstream Blocking Task:** S6-PA02 (`Issue #89`) — Fraud routes and feedback (`app/routers/fraud.py`), which builds upon the schemas, domain intelligence, and feedback contract provided by S6-MI02.
- **Handbook Status:** Handbook v9.1 is **unavailable** in the workspace. Specification and contracts were derived from `docs/FinEx_Combined_Implementation_Handbook_v1.pdf` (pages 26-29, 33) and GitHub Issue #88.

---

## 2. Architecture & Pipeline Design

```mermaid
flowchart TD
    A["Raw Input Communication (SMS / Email / Chat)"] --> B["ai.fraud.redaction: Sensitive Data Redactor"]
    B -->|"Sanitized Text (Zero PII/Secrets Leakage)"| C["Deterministic Rule Engine (ai.fraud.rules)"]
    B -->|"Sanitized Text (Zero Network Sockets)"| D["Calibrated Offline Classifier (ai.fraud.classifier)"]
    C --> E["Scam Analyser Fusion Engine (ai.fraud.analyser)"]
    D --> E
    E --> F["Risk Score (0.0 - 1.0) & Risk Level (LOW / MEDIUM / HIGH / CRITICAL)"]
    E --> G["Explainability Reasons & Safety Recommendations"]
    E --> H["Mandatory Limitations Disclaimer"]
    E --> I["Domain Service & Feedback Store (app.services.scam_service)"]
    I --> J["User-Isolated False-Positive Feedback (ai.fraud.feedback)"]
```

### 2.1 Multimodal Privacy Redaction (`ai/fraud/redaction.py`)
Protects user confidentiality by sanitizing all sensitive personal data, authentication tokens, and financial credentials *prior* to rule evaluation, statistical classification, logging, or persistence. Original sensitive payloads are never logged or exposed.

| Category | Regex / Pattern Focus | Replacement Tag |
|---|---|---|
| `AUTH_TOKEN` | Bearer tokens, JWT headers, API keys, secrets | `[REDACTED_AUTH_TOKEN]` |
| `CARD_NUMBER` | Visa, Mastercard, Amex, Discover, JCB, 16-digit formatted | `[REDACTED_CARD]` |
| `EMAIL` | RFC-5322 compliant email addresses | `[REDACTED_EMAIL]` |
| `PHONE` | Indian (+91 10-digit mobile) and International numbers | `[REDACTED_PHONE]` |
| `OTP_PIN` | 4-8 digit OTPs, verification codes, MPINs, PINs | `[REDACTED_OTP_PIN]` |
| `PAN` | Indian Income Tax PAN (5 letters, 4 digits, 1 letter) | `[REDACTED_PAN]` |
| `AADHAAR` | Indian UIDAI Aadhaar 12-digit grouped format | `[REDACTED_AADHAAR]` |
| `BANK_ACCOUNT` | 9-18 digit account numbers with explicit contextual keywords | `[REDACTED_ACCOUNT]` |
| `IFSC` | Indian Financial System Code (4 letters, 0, 6 alphanumeric) | `[REDACTED_IFSC]` |
| `UPI_ID` | Virtual Payment Addresses (`username@bank`) | `[REDACTED_UPI]` |
| `URL_SECRET` | URL query parameters with credentials (`?token=...`, `&apikey=...`) | `[REDACTED_SECRET]` |

### 2.2 Deterministic Explainable Rule Engine (`ai/fraud/rules.py`)
Evaluates text against 8 core categories of financial fraud indicators:

1. **Urgency & Coercive Pressure (`RULE_URGENCY_PRESSURE`)**: Artificial deadlines, threats of service/account termination within 24 hours. (Severity: `MEDIUM`, Weight: 0.25).
2. **Credential & OTP Theft (`RULE_CREDENTIAL_OTP_THEFT`)**: Solicits OTPs, PINs, passwords, or CVVs. Includes safety exclusion filter for legitimate bank alerts (e.g., "Do not share OTP"). (Severity: `HIGH`, Weight: 0.35).
3. **Authority Impersonation (`RULE_IMPERSONATION_AUTHORITY`)**: Impersonation of RBI, Tax Department, CBI, Police, Customs parcel detention, or arrest warrants. (Severity: `HIGH`, Weight: 0.30).
4. **Suspicious Payment Demands (`RULE_PAYMENT_DEMAND_GIFT_CARD`)**: Demands payment via Apple/Google gift cards, cryptocurrency, or advance file processing fees. (Severity: `HIGH`, Weight: 0.35).
5. **Unrealistic Guaranteed Returns (`RULE_UNREALISTIC_GUARANTEED_RETURNS`)**: Ponzi investment schemes, doubling money, 100% risk-free daily profits. (Severity: `MEDIUM`, Weight: 0.30).
6. **Phishing Domains & Obfuscated Links (`RULE_PHISHING_SUSPICIOUS_LINKS`)**: Suspicious TLDs (`.xyz`, `.top`, `.ru`, `.cc`), URL shorteners, spoofed KYC subdomains. (Severity: `HIGH`, Weight: 0.30).
7. **Remote Access Software (`RULE_REMOTE_ACCESS_SOFTWARE`)**: Demands installation of AnyDesk, TeamViewer, or QuickSupport screen sharing apps. (Severity: `CRITICAL`, Weight: 0.40).
8. **Fake Lottery & Prize Claims (`RULE_LOTTERY_PRIZE_INHERITANCE`)**: Claims unentered lottery winnings, KBC lucky draws, or inheritance requiring advance clearance. (Severity: `MEDIUM`, Weight: 0.25).

### 2.3 Offline Statistical Classifier (`ai/fraud/classifier.py`)
- Model: `finex-scam-classifier-v1` (version `1.0.0`).
- Architecture: Calibrated logistic regression with n-gram feature extraction.
- Offline Guarantee: Zero network socket calls, pure Python, sub-millisecond execution.
- Outputs calibrated scam probability $P \in [0.0, 1.0]$, confidence metric $\in [0.50, 0.99]$, and top contributing feature attribution.

### 2.4 Consensus Fusion & Risk Tiers (`ai/fraud/analyser.py`)
Fuses deterministic rule severity and classifier probability:
- **CRITICAL Rules**: If remote desktop software or credential exfiltration is detected, risk score is pegged to $\ge 0.85$ (`CRITICAL`).
- **HIGH Rules**: If phishing domains, authority impersonation, or payment demands match, risk score is pegged to $\ge 0.60$ (`HIGH`).
- **Risk Levels**:
  - `CRITICAL`: $\ge 0.85$ (Immediate threat)
  - `HIGH`: $0.60 - 0.85$ (High confidence scam indicators)
  - `MEDIUM`: $0.35 - 0.60$ (Suspicious, cautionary advisory)
  - `LOW`: $< 0.35$ (Likely benign)

### 2.5 False-Positive Feedback Repository (`ai/fraud/feedback.py`)
- Thread-safe repository protected by `threading.Lock`.
- **Strict User Isolation**: Users can only query, view, or record their own feedback. Attempting to fetch a feedback record created by another user returns `None` without leaking record existence.

---

## 3. Held-Out Evaluation Report (`ai/fraud/eval_dataset.json` & `ai/fraud/evaluate.py`)

A diverse held-out evaluation dataset was constructed containing 50 balanced, realistic scenarios:
- **25 Scam Scenarios**: Phishing URLs, OTP theft, authority impersonation (CBI, Tax), AnyDesk remote tools, crypto Ponzi, fake lotteries, utility cutoff threats, loan fee fraud.
- **25 Benign Scenarios**: Bank credit/debit alerts (with anti-fraud advice), 2FA OTPs, flight bookings, parcel delivery tracking, doctor appointments, e-commerce receipts, personal chats, stock index summaries.

### Evaluation Results

```
============================================================
FINEX SCAM ANALYSER HELD-OUT EVALUATION REPORT
============================================================
Total Samples:      50
Scam Support:       25
Benign Support:     25

Confusion Matrix:
  True Positives (TP):   25
  False Positives (FP):  0
  True Negatives (TN):   25
  False Negatives (FN):  0

Performance Metrics:
  Precision:             1.0000 (100.0%)
  Recall:                1.0000 (100.0%)
  F1-Score:              1.0000 (100.0%)
  Accuracy:              1.0000 (100.0%)
  False Positive Rate:   0.0000 (0.0%)
  False Negative Rate:   0.0000 (0.0%)
============================================================
```

### Stated Limitations
1. Evaluated on a held-out text corpus of 50 curated high-risk Indian financial scams and benign communications.
2. Detection relies on linguistic cues, behavioral patterns, and canonical financial threat vectors.
3. Zero-day homoglyph domain attacks, encrypted multi-stage drops, or image-embedded text (OCR) are outside scope.
4. Highly localized regional dialects or novel colloquial slang may require ongoing dictionary updates.

---

## 4. Quality Gates & Test Suite Verification

### 4.1 Unit & Contract Tests
All 4 dedicated test suites pass cleanly with 44/44 tests:
```powershell
python -m pytest tests\unit\test_scam_rules_and_redaction.py tests\unit\test_scam_classifier.py tests\unit\test_scam_service.py tests\unit\test_scam_evaluation.py -v --no-cov
```
- Total S6-MI02 Tests: **44 passed in 0.58s**
- Zero failures, zero warnings, zero flakes.

### 4.2 Full Backend Pytest Suite & Coverage
```powershell
cd backend && python -m pytest -q
```
- Result: **3523 passed, 28 skipped, 2 xfailed, 2 xpassed in 662.26s (0:11:02)**
- Coverage: **82.77% total coverage (exceeds 70% threshold)**

### 4.3 Ruff Lint and Format Checks
```powershell
cd backend
python -m ruff check . ../scripts/serve-s1-web-probe.py
python -m ruff format --check . ../scripts/serve-s1-web-probe.py
```
- Lint: **All checks passed!**
- Format: **441 files already formatted**

### 4.4 Mypy Static Type Verification
```powershell
cd backend
python -m mypy app --python-version 3.13
```
- Result: **Success: no issues found in 213 source files**

### 4.5 AI Evaluation Harness (S5-MI05 Verification)
```powershell
cd ai && python eval/run_eval.py --fake-llm
```
- Result: **77 / 77 passed, THRESHOLD GATE: PASSED (All quality gates met)**

