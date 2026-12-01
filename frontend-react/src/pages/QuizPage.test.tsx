import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QuizPage } from './QuizPage';
import { learningApi } from '../services/learningApi';

jest.mock('../services/learningApi', () => ({
  learningApi: {
    getQuiz: jest.fn(),
    submitQuiz: jest.fn(),
  },
}));

const mockedApi = learningApi as jest.Mocked<typeof learningApi>;

afterEach(() => jest.clearAllMocks());

test('requires all answers and submits the quiz to the persisted API', async () => {
  mockedApi.getQuiz.mockResolvedValue({
    quiz_id: 'needs-wants-quiz',
    lesson_id: 'needs-wants',
    title: 'Needs and Wants Check',
    questions: [{
      question_id: 'nw-1',
      prompt: 'Which item is usually a need?',
      options: [
        { option_id: 'a', text: 'Rent' },
        { option_id: 'b', text: 'Movie tickets' },
      ],
    }],
  });
  mockedApi.submitQuiz.mockResolvedValue({
    attempt_id: 'attempt-1',
    quiz_id: 'needs-wants-quiz',
    user_id: 'learner-a',
    score: 100,
    total_questions: 1,
    correct_answers: 1,
    passed: true,
    results: [{
      question_id: 'nw-1',
      selected_option_id: 'a',
      correct_option_id: 'a',
      is_correct: true,
    }],
    submitted_at: '2026-11-30T10:00:00Z',
  });

  render(
    <MemoryRouter initialEntries={['/quiz/needs-wants-quiz']}>
      <Routes>
        <Route path="/quiz/:id" element={<QuizPage />} />
      </Routes>
    </MemoryRouter>
  );

  fireEvent.click(await screen.findByRole('button', { name: 'Submit Quiz' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Answer all 1 questions');

  fireEvent.click(screen.getByRole('radio', { name: 'Rent' }));
  fireEvent.click(screen.getByRole('button', { name: 'Submit Quiz' }));

  expect(await screen.findByText(/Score: 100%/)).toBeInTheDocument();
  expect(mockedApi.submitQuiz).toHaveBeenCalledWith('needs-wants-quiz', [{
    question_id: 'nw-1',
    selected_option_id: 'a',
  }]);
});

test('shows quiz API errors', async () => {
  mockedApi.getQuiz.mockRejectedValue(new Error('Quiz not found.'));

  render(
    <MemoryRouter initialEntries={['/quiz/missing']}>
      <Routes>
        <Route path="/quiz/:id" element={<QuizPage />} />
      </Routes>
    </MemoryRouter>
  );

  expect(await screen.findByRole('alert')).toHaveTextContent('Quiz not found.');
  expect(screen.getByRole('link', { name: 'Back to Learning Hub' })).toHaveAttribute('href', '/learning');
});
