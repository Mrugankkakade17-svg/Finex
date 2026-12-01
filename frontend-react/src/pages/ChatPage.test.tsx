import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { ChatPage } from './ChatPage';
import { finexApiClient } from '../services/apiClient';
import { getActivePlatformBearerToken } from '../services/platformApi';

jest.mock('../services/platformApi', () => ({
  getActivePlatformBearerToken: jest.fn(),
}));

const getTokenMock = getActivePlatformBearerToken as jest.MockedFunction<typeof getActivePlatformBearerToken>;

const originalFetch = global.fetch;

afterEach(() => {
  global.fetch = originalFetch;
  getTokenMock.mockReset();
});

test('sends chat through the shared client and renders the API answer', async () => {
  getTokenMock.mockReturnValue('chat.jwt.token');
  const fetchMock = jest.fn().mockImplementation(async (_url: string, options?: RequestInit) => {
    if (options?.method === 'POST') {
      return {
        ok: true,
        json: async () => ({
          data: {
            conversation_id: 'conv-test',
            answer_text: 'A grounded answer.',
            citations: [{ source_title: 'FinEx Curriculum', section: 'Diversification' }],
            intent: 'CONCEPT_EDUCATION',
            safe_fallback_used: false,
            limitations_disclaimer: 'Educational insight only.',
          },
        }),
      };
    }
    return { ok: true, json: async () => ({ data: [] }) };
  });
  global.fetch = fetchMock as typeof global.fetch;
  render(<ChatPage />);

  fireEvent.change(screen.getByPlaceholderText(/ask ai about asset allocation/i), {
    target: { value: 'Explain diversification.' },
  });
  fireEvent.click(screen.getByRole('button', { name: /send/i }));

  expect(await screen.findByText('A grounded answer.')).toBeInTheDocument();
  await waitFor(() => expect(
    fetchMock.mock.calls.filter(([, options]) => options?.method === 'POST'),
  ).toHaveLength(1));
  expect(fetchMock).toHaveBeenCalledWith(
    `${finexApiClient.baseUrl}/api/v1/ai/chat`,
    expect.objectContaining({ method: 'POST', credentials: 'omit', redirect: 'error' }),
  );
  expect(fetchMock).toHaveBeenCalledWith(
    `${finexApiClient.baseUrl}/api/v1/ai/conversations?limit=20`,
    expect.objectContaining({ credentials: 'omit', headers: { Accept: 'application/json', Authorization: 'Bearer chat.jwt.token' } }),
  );
  const postCall = fetchMock.mock.calls.find(([, options]) => options?.method === 'POST');
  expect(JSON.parse(String(postCall![1].body))).toEqual({ message: 'Explain diversification.' });
  expect(screen.getByText(/citation: finex curriculum/i)).toBeInTheDocument();
});

test('shows a visible fallback state when the provider response is marked as fallback', async () => {
  global.fetch = jest.fn().mockImplementation(async (_url: string, options?: RequestInit) => {
    if (options?.method === 'POST') {
      return {
        ok: true,
        json: async () => ({
          data: {
            conversation_id: 'conv-fallback',
            answer_text: 'A safe deterministic answer.',
            citations: [],
            intent: 'CONCEPT_EDUCATION',
            safe_fallback_used: true,
            limitations_disclaimer: 'Safe deterministic fallback. Not personalized advice.',
          },
        }),
      };
    }
    return { ok: true, json: async () => ({ data: [] }) };
  }) as typeof global.fetch;

  render(<ChatPage />);
  fireEvent.change(screen.getByPlaceholderText(/ask ai about asset allocation/i), {
    target: { value: 'Explain allocation.' },
  });
  fireEvent.click(screen.getByRole('button', { name: /send/i }));

  expect(await screen.findByText('A safe deterministic answer.')).toBeInTheDocument();
  expect(screen.getByText('Fallback answer used')).toBeInTheDocument();
  expect(screen.getByText(/safe deterministic fallback/i)).toBeInTheDocument();
});

test('shows a graceful network error and fallback answer when the chat request fails', async () => {
  global.fetch = jest.fn().mockImplementation(async (_url: string, options?: RequestInit) => {
    if (options?.method === 'POST') return { ok: false, status: 503 };
    return { ok: true, json: async () => ({ data: [] }) };
  }) as typeof global.fetch;

  render(<ChatPage />);
  fireEvent.change(screen.getByPlaceholderText(/ask ai about asset allocation/i), {
    target: { value: 'Explain risk.' },
  });
  fireEvent.click(screen.getByRole('button', { name: /send/i }));

  expect(await screen.findByRole('alert')).toHaveTextContent(/safe educational fallback was shown/i);
  expect(await screen.findByText('Fallback answer used')).toBeInTheDocument();
});

test('loads conversation history and details with the active bearer token', async () => {
  getTokenMock.mockReturnValue('history.jwt.token');
  const fetchMock = jest.fn().mockImplementation(async (url: string) => {
    if (String(url).includes('/conversations/conv-history')) {
      return {
        ok: true,
        json: async () => ({
          data: {
            conversation_id: 'conv-history',
            messages: [
              { message_id: 'm1', role: 'user', content: 'What is diversification?' },
              {
                message_id: 'm2',
                role: 'assistant',
                content: 'Diversification spreads risk.',
                metadata: {
                  citations: [{ source_title: 'FinEx Curriculum', section: 'Diversification' }],
                  intent: 'CONCEPT_EDUCATION',
                  safe_fallback_used: false,
                },
              },
            ],
          },
        }),
      };
    }
    if (String(url).includes('/api/v1/ai/conversations')) {
      return {
        ok: true,
        json: async () => ({
          data: [{
            conversation_id: 'conv-history',
            title: 'What is diversification?',
            message_count: 2,
            updated_at: '2026-11-30T10:00:00Z',
          }],
        }),
      };
    }
    return { ok: true, json: async () => ({ data: [] }) };
  }) as typeof global.fetch;
  global.fetch = fetchMock;

  render(<ChatPage />);
  fireEvent.click(await screen.findByRole('button', { name: 'Open conversation What is diversification?' }));

  expect(await screen.findByText('Diversification spreads risk.')).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledWith(
    `${finexApiClient.baseUrl}/api/v1/ai/conversations/conv-history`,
    expect.objectContaining({
      headers: { Accept: 'application/json', Authorization: 'Bearer history.jwt.token' },
    }),
  );
});
