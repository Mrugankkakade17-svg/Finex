# S6-MI01 — Sentiment Adapter & Asynchronous Scoring Job Evidence

## 1. Task Identification
- **Task ID:** `S6-MI01`
- **Issue:** `#86` (`[Sprint 6] [S6-MI01] Sentiment adapter (FinBERT or labelled lexicon fallback) and job`)
- **Owner:** Mitali (`@mitali2701`)
- **Secondary Reviewer:** Mrugnak (`@Mrugankkakade17-svg`)
- **Branch:** `feature/s6-mi01` (branched from `origin/dev` SHA `8753ed3fd858bae6c6ec79a5dff790d886ded395`)
- **Target Branch:** `dev`
- **Dependencies:** `S6-MR02` (#85, news ingestion in `finex.news_articles`), `S6-MR01` (`fx_012_s6_mr01_news_sentiment_fraud.py` schema `finex.sentiment_scores`), `S0-MI02` (#12, CPU benchmark decision)

---

## 2. Implemented Files

### Production Modules
- `backend/app/ports/sentiment_port.py` — Typed `SentimentPort` protocol, `SentimentInput`, `SentimentResult` (`is_informational=True`, mandatory `INFORMATIONAL_SENTIMENT_DISCLAIMER`, probabilistic `confidence=None` when rule-based), and structured exceptions (`EmptySentimentInputError`, `SentimentModelLoadError`, `SentimentInferenceError`, `InvalidSentimentOutputError`, `SentimentUnavailableError`).
- `backend/app/adapters/sentiment/__init__.py` — Package exports and `create_sentiment_adapter` factory.
- `backend/app/adapters/sentiment/finbert_adapter.py` — Lazy-loaded, thread-safe `ProsusAI/finbert` adapter (`FinBERTSentimentAdapter`) with strict class-label mapping (`positive`, `negative`, `neutral`), finiteness & `[0, 1]` probability validation, normalization tolerance check, <= 64-char `finbert:<model>@<rev>` versioning, and injectable test backend.
- `backend/app/adapters/sentiment/lexicon_adapter.py` — Deterministic financial domain lexicon fallback (`LexiconSentimentAdapter`, `DEFAULT_LEXICON_VERSION = "lexicon:loughran-mcdonald-v1"`), NFKC normalization, clause-scoped 2-token negation window, normalized rule-based `lexicon_score` in `[-1.0, 1.0]`, and `confidence=None` / `probabilities=None`.
- `backend/app/adapters/sentiment/selector.py` — `ResilientSentimentAdapter` and `create_sentiment_adapter` enforcing the S0-MI02 API route guardrail (`execution_context="api"` never invokes FinBERT) and labelled lexicon fallback (`metadata["fallback_from"] = "finbert"`) without masking double-provider outages as neutral.
- `backend/app/jobs/score_sentiment.py` — Asynchronous CLI job (`python -m app.jobs.score_sentiment`) reading unscored `finex.news_articles` and persisting validated rows into `finex.sentiment_scores` using per-article committed transactions (`autocommit=True` + `with connection.transaction():`) and `ON CONFLICT (article_id, model_version) DO NOTHING`.

### Test Suites
- `backend/tests/unit/test_s6_mi01_sentiment_adapter.py` — Lexicon normalization/negation/edge/invalid-type tests, FinBERT lazy-load/output-validation/mapping tests, and S0-MI02 fallback/API-guardrail tests.
- `backend/tests/unit/test_s6_mi01_score_sentiment_job.py` — Job orchestration, empty/malformed skipping, per-article error isolation, savepoint rollback, idempotency, model-version upgrades, CLI exit codes, `--help`/`--dry-run`, and non-leaky logging tests.
- `backend/tests/integration/test_s6_mi01_sentiment_postgres.py` — PostgreSQL contract test (`@pytest.mark.postgres`) verifying end-to-end article-to-sentiment storage, duplicate conflict suppression, multi-version persistence, and foreign-key rejection.

---

## 3. Architecture, Data Flow & Operations Guide

### Architecture & Data Flow
1. **Asynchronous Worker Boundary:** `score_sentiment.py` executes outside FastAPI request handlers. Downstream routes query pre-computed rows in `finex.sentiment_scores` rather than running ML inference inline.
2. **Preflight & Version Resolution:** At job startup, `ResilientSentimentAdapter.prepare()` probes FinBERT once per worker (without reloading weights per article). If FinBERT cannot initialize and fallback is enabled, the adapter switches to `LexiconSentimentAdapter` before querying pending articles, recording `model_version="lexicon:loughran-mcdonald-v1"`.
3. **Article Retrieval (`FETCH_PENDING_SQL`) & Per-Article Fallback Isolation:** Selects public, user-independent rows from `finex.news_articles` that do not yet have a row in `finex.sentiment_scores` for the active `model_version` (and when running in `lexicon:*` mode, skips articles already scored by `finbert:*` to avoid downgrading higher-tier scores). When `prepare()` succeeds under `finbert:*` but per-article inference/output validation fails, `ResilientSentimentAdapter` attaches `metadata["fallback_for_model_version"]` while preserving `SentimentResult.model_version="lexicon:loughran-mcdonald-v1"`, and `score_sentiment.py` persists the row under a deterministic `<=64`-char `lexicon:fallback:<target>` version (`fallback_model_version`). Subsequent FinBERT runs for that same FinBERT version exclude `s.model_version = <fallback_version>` so failing newest articles do not starve older pending articles under `--limit`, while intentional standalone `lexicon:*` rows remain eligible for `finbert:*` upgrades and newer FinBERT revisions can still re-evaluate prior fallbacks.
4. **Informational-Only Scoring:** All results enforce `is_informational=True` and carry `INFORMATIONAL_SENTIMENT_DISCLAIMER`. Sentiment does not trigger trades, recommendations, balances, holdings, or risk profile changes.

### FinBERT vs. Lexicon Selection Rationale (`S0-MI02`)
Per `docs/evidence/s0_mi02_evidence.md` and `docs/ai/baseline.md`:
- On the baseline CPU (AMD Ryzen 5 7520U, 8 threads), `ProsusAI/finbert` (109.5M params, ~440 MB weights, +0.45 GB resident RAM) measured **115.03 ms** warm median latency (single headline) and **489.80 ms** warm median / **699.80 ms** max (batch of 10 headlines), exceeding an interactive sub-500 ms HTTP SLA.
- Because `torch` and `transformers` are also omitted from `backend/requirements.txt` for lean CI and runtime packaging, `FinBERTSentimentAdapter` loads lazily via optional imports (`FINBERT_LOCAL_FILES_ONLY=true` by default to prevent unplanned network downloads), and `ResilientSentimentAdapter` uses the labelled `LexiconSentimentAdapter` fallback whenever FinBERT is unavailable or disabled.

### Configuration & Running the Job
- `SENTIMENT_PROVIDER`: `auto` (default), `finbert`, or `lexicon`
- `SENTIMENT_ENABLE_FINBERT`: `true` (default) / `false` (disables FinBERT when `provider=auto`)
- `SENTIMENT_ALLOW_LEXICON_FALLBACK`: `true` (default) / `false` (fails loudly with `SentimentUnavailableError` instead of falling back)
- `FINBERT_MODEL_NAME`: default `ProsusAI/finbert`
- `FINBERT_MODEL_REVISION`: default `main`
- `FINBERT_LOCAL_FILES_ONLY`: `true` (default — requires pre-cached local Hugging Face weights when FinBERT is enabled; set `false` only during controlled model cache warm-up)
- `APP_PERSISTENCE=postgresql` and `APP_DATABASE_URL` (or `DATABASE_URL`) required for persistence.

Run from `backend/`:
```powershell
python -m app.jobs.score_sentiment --help
python -m app.jobs.score_sentiment --dry-run
python -m app.jobs.score_sentiment
```

---

## 4. Database Persistence & Idempotency
- **Target Migration:** Integrates cleanly with existing S6-MR01 migration `backend/alembic/versions/fx_012_s6_mr01_news_sentiment_fraud.py` (`revision = "s6mr01_fx012"`). **No migration files were created or modified.**
- **Schema Mapping (`finex.sentiment_scores`):**
  - `score_id`: deterministic `uuid5(NAMESPACE_URL, f"sentiment:{article_id}:{model_version}")`
  - `article_id`: FK to `finex.news_articles.article_id` (`ON DELETE CASCADE`)
  - `ticker`: uppercased ticker capped at 32 chars (or `NULL`)
  - `label`: strictly `'positive' | 'negative' | 'neutral'` (`ck_sentiment_scores_label`)
  - `confidence`: genuine `[0.0, 1.0]` probability for FinBERT; `0.0` persisted for lexicon scoring alongside explicit `lexicon:*` `model_version` (satisfying `NOT NULL` + `ck_sentiment_scores_confidence` without fabricating probabilistic confidence)
  - `model_version`: exact `finbert:<model>@<rev>` or `lexicon:<id>` (`VARCHAR(64)`)
  - `is_informational`: always `True`
- **Idempotency & Concurrency:** Backed by database constraint `uq_sentiment_scores_article_model` (`UNIQUE (article_id, model_version)`) and `ON CONFLICT (article_id, model_version) DO NOTHING`. Because the store opens its PostgreSQL connection with `autocommit=True`, each write inside `with connection.transaction():` commits independently or rolls back on failure without leaving an outer transaction open.

---

## 5. Verification Results (Observed Outputs)

### 5.1 Focused S6-MI01 Suite & Statement Coverage
Command (from `backend/`):
```powershell
.\.venv\Scripts\python.exe -m pytest -o addopts="" --cov=app.ports.sentiment_port --cov=app.adapters.sentiment --cov=app.jobs.score_sentiment --cov-report=term-missing tests/unit/test_s6_mi01_sentiment_adapter.py tests/unit/test_s6_mi01_score_sentiment_job.py tests/integration/test_s6_mi01_sentiment_postgres.py -q
```
Observed output:
```text
Name                                        Stmts   Miss  Cover   Missing
-------------------------------------------------------------------------
app\adapters\sentiment\__init__.py              4      0   100%
app\adapters\sentiment\finbert_adapter.py     149     44    70%   49, 57, 73, 79-101, 105-116, 119-136, 182, 187, 189, 191, 193, 198, 250, 252, 259
app\adapters\sentiment\lexicon_adapter.py      84      6    93%   320, 339, 343, 413-415
app\adapters\sentiment\selector.py            121     17    86%   41-46, 77, 80, 96, 112, 121, 171, 197, 202-204, 219
app\jobs\score_sentiment.py                   242     23    90%   167, 192, 194, 196, 202, 206, 220, 226, 230, 270, 311, 313, 315, 317, 341, 350-351, 356-357, 369-370, 440, 535
app\ports\sentiment_port.py                    58      3    95%   96, 98, 100
-------------------------------------------------------------------------
TOTAL                                         658     93    86%
51 passed, 2 skipped in 1.53s
EXIT_FOCUSED=0
```
*(The 2 skipped tests are `@pytest.mark.postgres` integration tests in `tests/integration/test_s6_mi01_sentiment_postgres.py`, which skip locally when `APP_DATABASE_URL` / `DATABASE_URL` is unset and execute against PostgreSQL in CI.)*

### 5.2 S6 Regression Suite
Command (from `backend/`):
```powershell
.\.venv\Scripts\python.exe -m pytest -o addopts="" tests/unit/test_s6_mi01_sentiment_adapter.py tests/unit/test_s6_mi01_score_sentiment_job.py tests/integration/test_s6_mi01_sentiment_postgres.py tests/test_s6_mr02_ingest_news.py tests/unit/test_s6_mr01_migrations.py tests/test_alembic_heads.py -q
```
Observed output:
```text
74 passed, 2 skipped in 1.28s
EXIT_S6_REG=0
```

### 5.3 Full Backend Suite
Command (from `backend/`):
```powershell
.\.venv\Scripts\python.exe -u -m pytest -q
```
Observed output:
```text
TOTAL                                                  15653   2593    83%
Required test coverage of 70% reached. Total coverage: 83.43%
3850 passed, 35 skipped, 2 xfailed, 2 xpassed, 2895 warnings in 819.19s (0:13:39)
EXIT_FULL_PYTEST=0
```

### 5.4 Static Analysis & CLI Checks
| Check | Command (from `backend/` unless noted) | Observed Result |
|---|---|---|
| **Ruff Lint** | `.\.venv\Scripts\ruff.exe check . ../scripts/serve-s1-web-probe.py` | `All checks passed!` (`exit 0`) |
| **Ruff Format** | `.\.venv\Scripts\ruff.exe format --check . ../scripts/serve-s1-web-probe.py` | `477 files already formatted` (`exit 0`) |
| **Mypy (Linux target)** | `.\.venv\Scripts\mypy.exe app verify_s1_application.py ... --platform linux --python-version 3.13` | `Success: no issues found in 235 source files` (`exit 0`) |
| **Mypy (Win32 target)** | `.\.venv\Scripts\mypy.exe app verify_s1_application.py ... --platform win32 --python-version 3.13` | `Success: no issues found in 235 source files` (`exit 0`) |
| **Job CLI `--help`** | `.\.venv\Scripts\python.exe -m app.jobs.score_sentiment --help` | Printed CLI options (`exit 0`) |
| **Diff Whitespace** | `git diff --check` (repo root) | Clean (`exit 0`) |

---

## 6. Known Limitations & Non-Modification Confirmation
1. **Optional ML runtime dependencies:** `torch` and `transformers` are not included in `backend/requirements.txt`, so environments without cached `ProsusAI/finbert` weights automatically execute the labelled `LexiconSentimentAdapter` fallback (with `scoring_method="lexicon"` and `model_version="lexicon:loughran-mcdonald-v1"`). Real `TransformersFinBERTBackend` weight loading (`_TransformersFinBERTBackend`) requires `torch` + `transformers` + cached `ProsusAI/finbert` weights and is therefore excluded from network-free unit tests.
2. **Database `confidence` NOT NULL constraint:** `finex.sentiment_scores.confidence` in `fx_012` is `FLOAT NOT NULL CHECK (0.0 <= confidence <= 1.0)`. To avoid fabricating probabilities for deterministic lexicon results, `SentimentResult.confidence` remains `None` at the port/adapter layer while `0.0` is persisted alongside the explicit `lexicon:*` `model_version`.
3. **Lexicon limitations:** Bag-of-words financial polarity with a 2-token clause-scoped negation window cannot capture complex sarcasm, multi-clause coreference, or domain-specific numerical surprises the way fine-tuned transformer models can.
4. **Local PostgreSQL skip:** Live PostgreSQL execution of `test_s6_mi01_sentiment_postgres.py` requires `DATABASE_URL` / `APP_DATABASE_URL` (verified by GitHub Actions `Backend Postgres Tests`).
5. **Scope confirmation:** No existing frozen API routes, unrelated services, or Alembic migration files were modified.
