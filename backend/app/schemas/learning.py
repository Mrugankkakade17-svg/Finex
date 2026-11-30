from pydantic import BaseModel, Field


class LessonSummary(BaseModel):
    lesson_id: str
    module_id: str
    title: str
    summary: str
    source: str | None = None
    licence: str | None = None
    order: int
    estimated_minutes: int
    is_completed: bool = False
    quiz_id: str | None = None


class LessonDetail(LessonSummary):
    content: str
    quiz_id: str | None = None


class LearningModule(BaseModel):
    module_id: str
    title: str
    description: str
    source: str | None = None
    licence: str | None = None
    order: int
    lesson_count: int
    lessons: list[LessonSummary] = Field(default_factory=list)
    progress_percent: int = 0


class QuizOption(BaseModel):
    option_id: str
    text: str


class QuizQuestion(BaseModel):
    question_id: str
    prompt: str
    options: list[QuizOption]
    source: str | None = None
    licence: str | None = None


class Quiz(BaseModel):
    quiz_id: str
    lesson_id: str
    title: str
    questions: list[QuizQuestion]
    source: str | None = None
    licence: str | None = None


class QuizAnswerSubmission(BaseModel):
    question_id: str
    selected_option_id: str


class QuizAttemptRequest(BaseModel):
    answers: list[QuizAnswerSubmission] = Field(min_length=1)


class QuestionResult(BaseModel):
    question_id: str
    selected_option_id: str
    correct_option_id: str
    is_correct: bool


class QuizAttemptResult(BaseModel):
    attempt_id: str
    quiz_id: str
    user_id: str
    score: int
    total_questions: int
    correct_answers: int
    passed: bool
    results: list[QuestionResult]
    submitted_at: str


class LearningProgress(BaseModel):
    user_id: str
    completed_lessons: int
    total_lessons: int
    progress_percent: int
    passed_quizzes: int
    attempt_count: int
