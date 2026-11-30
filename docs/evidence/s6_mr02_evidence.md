# S6-MR02 RSS news ingestion evidence

## Implementation

- Added `backend/app/ports/news_provider.py` with an injectable RSS/Atom provider,
  bounded HTTP reads, source names, UTC publication-time parsing, and feed configuration.
- Added `backend/app/jobs/ingest_news.py` to fetch configured feeds and insert into
  the S6-MR01 `finex.news_articles` table. SHA-256 of the canonical article URL
  is stored as `url_hash`; `ON CONFLICT (url_hash) DO NOTHING` makes reruns safe.
- Added focused tests for RSS and Atom parsing, relative Atom links, Atom's
  default alternate relation, timezone conversion, bad input, failure isolation,
  publication-date precedence over Atom `updated`, URL hash stability, and
  duplicate insert handling. GUID fallback accepts only absolute HTTP(S)
  permalinks and skips opaque identifiers and GUIDs marked `isPermaLink="false"`.

## Verification

Run from `backend`:

```text
python -m ruff check .
All checks passed!

python -m ruff format --check .
441 files already formatted

python -m pytest -q -o addopts='' tests/test_s6_mr02_ingest_news.py
17 passed
```

The full command `python -m pytest -q` remains incomplete. An earlier attempt
reached 72% before being stopped because it was taking too long. A later
diagnostic run collected 3,584 tests, then stalled at
`tests/contract/test_auth_contract.py::TestSuccessEnvelope::test_google_callback_success_shape`.
Running that single test with pytest's faulthandler showed it blocked while
Starlette's `TestClient` initialized AnyIO's asyncio portal: Python 3.14.7 was
waiting in Windows `socket.accept()` while creating the Proactor event loop's
internal socket pair. This local environment limitation prevented the full
suite from reaching completion; the full suite is not reported as passing.
No live RSS service or PostgreSQL database was used in the focused tests; the
provider network and insert writer were exercised with deterministic test
doubles.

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

