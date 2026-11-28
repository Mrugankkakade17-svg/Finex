# S5-PA01 Evidence — Conversation persistence and `/ai/conversations`

**Issue:** [#79](https://github.com/Mrugankkakade17-svg/Finex/issues/79)  
**Target branch:** `dev`

## Delivered

- Persist each authenticated chat turn as a user message and assistant message.
- Add authenticated `GET /api/v1/ai/conversations` to list the current user's conversations, newest first, with a bounded `limit` parameter.
- Add authenticated `GET /api/v1/ai/conversations/{conversation_id}` to retrieve the transcript and assistant response metadata.
- Scope every list and detail query to the authenticated principal. A conversation owned by a different user returns 404.
- Add SQLite local persistence and a reversible PostgreSQL migration for `finex.ai_conversations` and `finex.ai_conversation_messages`.
- Update the Alembic single-head contract and add endpoint coverage for creation, continuation, listing, retrieval, authentication, and cross-user isolation.

## Verification

```text
.venv/Scripts/python -m pytest -q -o addopts='' tests/test_alembic_heads.py tests/integration/test_ai_conversations_api.py tests/unit/test_ai_assistant_auth.py tests/unit/test_ai_refusal_case.py
65 passed, 57 warnings

.venv/Scripts/python -m ruff check .
All checks passed!

.venv/Scripts/python -m ruff format --check .
415 files already formatted

.venv/Scripts/python -m alembic heads
s5pa01_ai_conversations (head)

.venv/Scripts/python -m alembic upgrade head --sql
Completed; generated PostgreSQL SQL through s5pa01_ai_conversations.

.venv/Scripts/python -m alembic downgrade s5pa01_ai_conversations:s5mr01_fx011 --sql
Completed; generated downgrade SQL dropping messages before conversations.
```

The warnings are existing FastAPI and Starlette deprecations. The full backend pytest suite was started but stopped after several minutes because of its long runtime; the focused tests above completed. A live PostgreSQL migration round-trip was not run locally.

## Storage and privacy

The PostgreSQL migration follows `s5mr01_fx011`; its downgrade removes the message table before the conversation table. Conversation and message primary/foreign keys include `user_id`, and API reads filter by the principal's `user_id`. SQLite creates the equivalent tables on demand for local use.
