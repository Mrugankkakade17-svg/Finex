# S5-NI01 Evidence: Learning Lessons and Quiz Banks

## Task

- Task ID: `S5-NI01`
- Sprint: Sprint 5: Privacy Resilience & Spending Analytics
- Assignee: Nilisha (`@NilishaBhole`)
- Secondary Reviewer: Payal
- Dependency: `S5-MR02`
- Feature branch: `feature/s5-ni01`

## Delivered content

Added three authored, licensed Markdown modules under `data/learning/`:

- `budgeting-basics.md`
- `investing-foundations.md`
- `suitability-and-risk.md`

Every module, lesson, quiz bank, and individual quiz question has explicit `Source` and `Licence` metadata. The repository's Apache-2.0 license covers FinEx-authored material, and each educational summary/question identifies its reference source.

The learning service loads these Markdown files into the existing read-only catalog at startup. The learning API returns source/licence fields on modules, lessons, quiz banks, and quiz questions. Existing learning module/quiz identifiers and progress persistence remain unchanged; quiz answer keys remain hidden before submission.

## Verification

Run from `backend/`:

```text
python -m pytest -q --no-cov tests/unit/test_s5_ni01_learning_content.py tests/unit/test_s5_mr02_learning.py tests/contract/test_s5_mr02_learning_api.py
```

Observed result: `27 passed`

```text
python -m ruff check app/services/learning_service.py app/schemas/learning.py tests/unit/test_s5_ni01_learning_content.py tests/contract/test_s5_mr02_learning_api.py
```

Observed result: `All checks passed!`

The tests verify:

- Markdown module, lesson, quiz-bank, and per-question source/licence metadata.
- Quiz question count, answer keys, explanations, and metadata parsing.
- Authenticated API delivery of authored material and attribution.
- No answer key or passing score is exposed before quiz submission.
- Existing learning service persistence, isolation, and API contracts.

The full quality command was run from `backend/`:

```text
python -m ruff check .
```

Result: passed (`All checks passed!`)

```text
python -m pytest -q
```

Result: `3483 passed, 28 skipped, 2 xfailed, 2 xpassed` (82.69% coverage; 2490 warnings). PowerShell launchers required a process-scoped execution-policy bypass in this environment; the machine and user policies were not changed.

The full-suite invocation was:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force; python -m pytest -q
```
