import { finexApiClient } from './apiClient';
import { getActivePlatformBearerToken } from './platformApi';

export interface LessonSummary {
  lesson_id: string;
  module_id: string;
  title: string;
  summary: string;
  order: number;
  estimated_minutes: number;
  is_completed: boolean;
  quiz_id?: string | null;
}

export interface LearningModule {
  module_id: string;
  title: string;
  description: string;
  order: number;
  lesson_count: number;
  lessons: LessonSummary[];
  progress_percent: number;
}

export interface LearningProgress {
  user_id: string;
  completed_lessons: number;
  total_lessons: number;
  progress_percent: number;
  passed_quizzes: number;
  attempt_count: number;
}

export interface QuizOption {
  option_id: string;
  text: string;
}

export interface QuizQuestion {
  question_id: string;
  prompt: string;
  options: QuizOption[];
}

export interface Quiz {
  quiz_id: string;
  lesson_id: string;
  title: string;
  questions: QuizQuestion[];
}

export interface QuestionResult {
  question_id: string;
  selected_option_id: string;
  correct_option_id: string;
  is_correct: boolean;
}

export interface QuizAttemptResult {
  attempt_id: string;
  quiz_id: string;
  user_id: string;
  score: number;
  total_questions: number;
  correct_answers: number;
  passed: boolean;
  results: QuestionResult[];
  submitted_at: string;
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' ? value as Record<string, unknown> : null;
}

async function learningRequest<T>(path: string, method: 'GET' | 'POST' = 'GET', body?: unknown): Promise<T> {
  const token = getActivePlatformBearerToken();
  const response = await finexApiClient.request(path, {
    method,
    ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
    ...(body !== undefined ? { headers: { 'Content-Type': 'application/json' } } : {}),
    ...(token ? { accessToken: token } : {}),
  });
  const payload = asRecord(await response.json().catch(() => null));
  if (!response.ok) {
    const detail = asRecord(payload?.detail);
    const message = typeof payload?.detail === 'string'
      ? payload.detail
      : typeof detail?.message === 'string'
        ? detail.message
        : 'The learning service request failed.';
    throw new Error(message);
  }
  if (!payload || payload.success !== true || !('data' in payload)) {
    throw new Error('The learning service returned an unexpected response.');
  }
  return payload.data as T;
}

export const learningApi = {
  listModules: () => learningRequest<LearningModule[]>('/api/v1/learning/modules'),
  getProgress: () => learningRequest<LearningProgress>('/api/v1/learning/progress'),
  completeLesson: (lessonId: string) =>
    learningRequest<unknown>(`/api/v1/learning/lessons/${encodeURIComponent(lessonId)}/complete`, 'POST'),
  getQuiz: (quizId: string) =>
    learningRequest<Quiz>(`/api/v1/learning/quizzes/${encodeURIComponent(quizId)}`),
  submitQuiz: (quizId: string, answers: Array<{ question_id: string; selected_option_id: string }>) =>
    learningRequest<QuizAttemptResult>(
      `/api/v1/learning/quizzes/${encodeURIComponent(quizId)}/attempts`,
      'POST',
      { answers }
    ),
};
