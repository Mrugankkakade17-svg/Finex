# S5-MR02 Learning Backend Evidence

## Summary

Implemented the Sprint 5 learning backend for modules, lessons, quizzes, quiz attempts,
lesson completion, and per-user progress.

## Security and isolation

- Every module, lesson, quiz attempt, completion, and progress operation is keyed by the
  authenticated principal's `user_id`.
- Cross-user attempts and progress are isolated in separate in-memory stores.
- Quiz definitions returned by `GET /api/v1/learning/quizzes/{quiz_id}` contain only
  question and option content. Correct answer identifiers and passing thresholds are
  intentionally withheld until submission.
- Correct answers are returned only in the submitted attempt result.

## API surface

- `GET /api/v1/learning/modules`
- `GET /api/v1/learning/modules/{module_id}`
- `GET /api/v1/learning/modules/{module_id}/lessons`
- `GET /api/v1/learning/lessons`
- `GET /api/v1/learning/lessons/{lesson_id}`
- `POST /api/v1/learning/lessons/{lesson_id}/complete`
- `GET /api/v1/learning/quizzes/{quiz_id}`
- `POST /api/v1/learning/quizzes/{quiz_id}/attempts`
- `POST /api/v1/learning/quizzes/{quiz_id}/submit`
- `GET /api/v1/learning/attempts/{attempt_id}`
- `GET /api/v1/learning/progress`

## Database

Migration `s5mr02_fx012` follows the current S5-MR01 migration head and creates tables for
learning modules, lessons, quizzes, quiz questions, quiz attempts, and lesson progress.
The migration provides ordered downgrade statements and can be run upgrade -> downgrade ->
upgrade.

## Verification

Run from `backend/`:

```text
python -m ruff check .
python -m pytest -q
```
