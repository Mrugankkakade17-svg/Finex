import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { LearningPage } from './LearningPage';
import { learningApi } from '../services/learningApi';

jest.mock('../services/learningApi', () => ({
  learningApi: {
    listModules: jest.fn(),
    getProgress: jest.fn(),
    completeLesson: jest.fn(),
  },
}));

const mockedApi = learningApi as jest.Mocked<typeof learningApi>;

afterEach(() => jest.clearAllMocks());

test('loads persisted modules and progress and completes a lesson', async () => {
  mockedApi.listModules
    .mockResolvedValueOnce([{
      module_id: 'budgeting-basics',
      title: 'Budgeting Basics',
      description: 'Build a monthly plan.',
      order: 1,
      lesson_count: 1,
      lessons: [{
        lesson_id: 'needs-wants',
        module_id: 'budgeting-basics',
        title: 'Needs, Wants, and Goals',
        summary: 'Separate spending.',
        order: 1,
        estimated_minutes: 8,
        is_completed: false,
        quiz_id: 'needs-wants-quiz',
      }],
      progress_percent: 0,
    }])
    .mockResolvedValueOnce([{
      module_id: 'budgeting-basics',
      title: 'Budgeting Basics',
      description: 'Build a monthly plan.',
      order: 1,
      lesson_count: 1,
      lessons: [{
        lesson_id: 'needs-wants',
        module_id: 'budgeting-basics',
        title: 'Needs, Wants, and Goals',
        summary: 'Separate spending.',
        order: 1,
        estimated_minutes: 8,
        is_completed: true,
        quiz_id: 'needs-wants-quiz',
      }],
      progress_percent: 100,
    }]);
  mockedApi.getProgress
    .mockResolvedValueOnce({
      user_id: 'learner-a',
      completed_lessons: 0,
      total_lessons: 2,
      progress_percent: 0,
      passed_quizzes: 0,
      attempt_count: 0,
    })
    .mockResolvedValueOnce({
      user_id: 'learner-a',
      completed_lessons: 1,
      total_lessons: 2,
      progress_percent: 50,
      passed_quizzes: 0,
      attempt_count: 0,
    });
  mockedApi.completeLesson.mockResolvedValue({} as never);

  render(<MemoryRouter><LearningPage /></MemoryRouter>);

  expect(await screen.findByText('Needs, Wants, and Goals')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Mark lesson complete' }));

  await waitFor(() => expect(mockedApi.completeLesson).toHaveBeenCalledWith('needs-wants'));
  expect(await screen.findByText('Completed')).toBeInTheDocument();
  expect(screen.getByText(/Progress: 50%/)).toBeInTheDocument();
});

test('shows loading and API error states', async () => {
  mockedApi.listModules.mockRejectedValue(new Error('Learning service unavailable.'));
  mockedApi.getProgress.mockRejectedValue(new Error('Learning service unavailable.'));

  render(<MemoryRouter><LearningPage /></MemoryRouter>);

  expect(await screen.findByRole('alert')).toHaveTextContent('Learning service unavailable.');
  expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument();
});
