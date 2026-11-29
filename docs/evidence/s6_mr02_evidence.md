# S6-MR02 RSS news ingestion evidence

## Implementation

- Added `backend/app/ports/news_provider.py` with an injectable RSS/Atom provider,
  bounded HTTP reads, source names, UTC publication-time parsing, and feed configuration.
- Added `backend/app/jobs/ingest_news.py` to fetch configured feeds and insert into
  the S6-MR01 `finex.news_articles` table. SHA-256 of the canonical article URL
  is stored as `url_hash`; `ON CONFLICT (url_hash) DO NOTHING` makes reruns safe.
- Added focused tests for RSS and Atom parsing, timezone conversion, bad input,
  failure isolation, URL hash stability, and duplicate insert handling.

## Verification

Run from `backend`:

```text
python -m ruff check .
All checks passed!

python -m pytest -q -o addopts='' tests/test_s6_mr02_ingest_news.py
12 passed in 0.20s
```

The full command `python -m pytest -q` was attempted twice. The first run
reached 72% of the collected tests without reporting a failure, but was stopped
because the full suite was taking too long. A diagnostic rerun collected 3,584
tests, passed its initial store-contract cases, then made no progress at
`tests/contract/test_auth_contract.py::TestSuccessEnvelope::test_google_callback_success_shape`.
That run was stopped after waiting for progress. The full-suite result remains
incomplete and is not claimed as passing. No live RSS service or PostgreSQL
database was used in the focused tests; the provider network and insert writer
were exercised with deterministic test doubles.

## Feed configuration

Set `NEWS_RSS_FEEDS` to comma-separated URLs, optionally prefixed with a source
name, for example:

```text
NEWS_RSS_FEEDS=Reuters=https://example.test/rss,https://wire.example/atom
```

The job requires `APP_PERSISTENCE=postgresql` and `APP_DATABASE_URL` (or
`DATABASE_URL`) for the database that has the S6-MR01 migration applied. Run it
from `backend` with `python -m app.jobs.ingest_news` and schedule it outside the
API process.
