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

Each lesson and quiz bank has explicit `Source` and `Licence` metadata. FinEx-authored text is licensed under Apache-2.0, with authoritative educational sources identified in each item.

## Verification

Run the focused content validator from `backend/`:

```text
python -m pytest -q --no-cov tests/unit/test_s5_ni01_learning_content.py
```

Observed result: `2 passed in 0.11s`

```text
python -m ruff check tests/unit/test_s5_ni01_learning_content.py
```

Observed result: `All checks passed!`

The validator checks:

- The required learning modules exist.
- Every lesson and quiz section has source metadata.
- Every lesson and quiz section has licence metadata.
- Every quiz has at least three questions.
- Every question has exactly one A-D answer and an explanation.
