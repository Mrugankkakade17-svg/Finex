from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request

from app.auth.principal import Principal, get_current_principal
from app.core.responses import APIResponse
from app.schemas.learning import (
    LearningModule,
    LearningProgress,
    LessonDetail,
    LessonSummary,
    Quiz,
    QuizAttemptRequest,
    QuizAttemptResult,
)
from app.services import learning_service

router = APIRouter(
    prefix="/api/v1/learning",
    tags=["Sprint 5 - Learning"],
    dependencies=[Depends(get_current_principal)],
)


def _correlation_id(request: Request) -> str:
    return getattr(request.state, "correlation_id", str(uuid4()))


@router.get("/modules")
def list_modules(request: Request, principal: Principal = Depends(get_current_principal)):
    data = [LearningModule(**item) for item in learning_service.list_modules(principal.user_id)]
    return APIResponse.success(
        message="Learning modules retrieved",
        data=[item.model_dump() for item in data],
        correlation_id=_correlation_id(request),
    )


@router.get("/modules/{module_id}")
def get_module(
    module_id: str,
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    item = learning_service.get_module(principal.user_id, module_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Learning module not found.")
    return APIResponse.success(
        message="Learning module retrieved",
        data=LearningModule(**item).model_dump(),
        correlation_id=_correlation_id(request),
    )


@router.get("/modules/{module_id}/lessons")
def list_module_lessons(
    module_id: str,
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    if learning_service.get_module(principal.user_id, module_id) is None:
        raise HTTPException(status_code=404, detail="Learning module not found.")
    items = [
        LessonSummary(**item)
        for item in learning_service.list_lessons(principal.user_id, module_id)
    ]
    return APIResponse.success(
        message="Lessons retrieved",
        data=[item.model_dump() for item in items],
        correlation_id=_correlation_id(request),
    )


@router.get("/lessons")
def list_lessons(request: Request, principal: Principal = Depends(get_current_principal)):
    items = [
        LessonSummary(**item)
        for item in learning_service.list_lessons(principal.user_id)
    ]
    return APIResponse.success(
        message="Lessons retrieved",
        data=[item.model_dump() for item in items],
        correlation_id=_correlation_id(request),
    )


@router.get("/lessons/{lesson_id}")
def get_lesson(
    lesson_id: str,
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    item = learning_service.get_lesson(principal.user_id, lesson_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Lesson not found.")
    return APIResponse.success(
        message="Lesson retrieved",
        data=LessonDetail(**item).model_dump(),
        correlation_id=_correlation_id(request),
    )


@router.post("/lessons/{lesson_id}/complete")
def complete_lesson(
    lesson_id: str,
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    item = learning_service.mark_lesson_complete(principal.user_id, lesson_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Lesson not found.")
    return APIResponse.success(
        message="Lesson completed",
        data=LessonDetail(**item).model_dump(),
        correlation_id=_correlation_id(request),
    )


@router.get("/quizzes/{quiz_id}")
def get_quiz(
    quiz_id: str,
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    item = learning_service.get_quiz(quiz_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Quiz not found.")
    return APIResponse.success(
        message="Quiz retrieved",
        data=Quiz(**item).model_dump(),
        correlation_id=_correlation_id(request),
    )


def _submit_quiz_attempt(
    quiz_id: str,
    payload: QuizAttemptRequest,
    request: Request,
    principal: Principal,
):
    answers = [answer.model_dump() for answer in payload.answers]
    try:
        item = learning_service.submit_quiz(principal.user_id, quiz_id, answers)
    except HTTPException as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return APIResponse.success(
        message="Quiz submitted",
        data=QuizAttemptResult(**item).model_dump(),
        correlation_id=_correlation_id(request),
    )


@router.post("/quizzes/{quiz_id}/attempts")
def submit_quiz_attempt(
    quiz_id: str,
    payload: QuizAttemptRequest,
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    return _submit_quiz_attempt(quiz_id, payload, request, principal)


@router.post("/quizzes/{quiz_id}/submit")
def submit_quiz_alias(
    quiz_id: str,
    payload: QuizAttemptRequest,
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    return _submit_quiz_attempt(quiz_id, payload, request, principal)


@router.get("/attempts/{attempt_id}")
def get_attempt(
    attempt_id: str,
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    item = learning_service.get_attempt(principal.user_id, attempt_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Quiz attempt not found.")
    return APIResponse.success(
        message="Quiz attempt retrieved",
        data=QuizAttemptResult(**item).model_dump(),
        correlation_id=_correlation_id(request),
    )


@router.get("/progress")
def get_progress(request: Request, principal: Principal = Depends(get_current_principal)):
    item = learning_service.get_progress(principal.user_id)
    return APIResponse.success(
        message="Learning progress retrieved",
        data=LearningProgress(**item).model_dump(),
        correlation_id=_correlation_id(request),
    )
