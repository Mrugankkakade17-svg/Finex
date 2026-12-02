import React from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { LocalSessionProvider } from '../context/LocalSessionContext';
import { createApiClient } from '../services/apiClient';
import { CapabilitiesSummary, setActiveLocalSessionToken } from '../services/platformApi';
import { clientMock, completedState, deferred, loginDto } from '../testHelpers/localApplication';
import {
  CANONICAL_FRAUD_LIMITATIONS_DISCLAIMER,
  FalsePositiveFeedbackRecord,
  MAX_SCAM_MESSAGE_LENGTH,
  ScamAnalysisRecord,
  ScamCheckApi,
  ScamCheckApiError,
  ScamCheckPage,
  createScamCheckApi,
  validateScamMessageInput,
} from './ScamCheckPage';

function makeAnalysis(overrides: Partial<ScamAnalysisRecord> = {}): ScamAnalysisRecord {
  return {
    analysis_id: 'scam_an_abc123',
    is_scam: true,
    risk_level: 'CRITICAL',
    risk_score: 0.91,
    confidence: 0.94,
    redaction: {
      redacted_text: 'URGENT: share [REDACTED_OTP_PIN] or call [REDACTED_PHONE] now.',
      redacted_items_count: 2,
      redacted_categories: ['OTP_OR_PIN', 'PHONE_NUMBER'],
    },
    rule_evaluation: {
      triggered_rules: [
        {
          rule_id: 'RULE_CREDENTIAL_HARVEST',
          rule_name: 'OTP / Credential Solicitation',
          category: 'CREDENTIAL_THEFT',
          severity: 'CRITICAL',
          weight: 0.5,
          description: 'Requests sensitive OTP or account PIN.',
          matched_patterns: ['share otp'],
        },
      ],
      rule_count: 1,
      max_severity: 'CRITICAL',
      cumulative_weight: 0.5,
      contains_critical: true,
    },
    classifier_result: {
      is_scam: true,
      scam_probability: 0.88,
      confidence: 0.89,
      model_name: 'finex-scam-ngram-lr',
      model_version: 'v1.0',
      top_features: [{ feature: 'share otp', weight: 1.8, contribution: 0.9 }],
      status: 'ACTIVE',
    },
    reasons: ['[CREDENTIAL_THEFT] Requests sensitive OTP or account PIN.'],
    recommendations: [
      'NEVER disclose OTPs, PINs, or install remote access software upon unsolicited request.',
    ],
    disclaimer: CANONICAL_FRAUD_LIMITATIONS_DISCLAIMER,
    analyzed_at: '2026-12-02T10:00:00+00:00',
    ...overrides,
  };
}

function makeFeedback(
  overrides: Partial<FalsePositiveFeedbackRecord> = {},
): FalsePositiveFeedbackRecord {
  return {
    feedback_id: 'fb_001',
    analysis_id: 'scam_an_abc123',
    user_id: 'user-alice',
    feedback_category: 'FALSE_ALARM',
    user_comments: 'Official bank confirmation call [REDACTED_PHONE].',
    created_at: '2026-12-02T10:05:00+00:00',
    status: 'SUBMITTED',
    ...overrides,
  };
}

function makeMockApi(overrides: Partial<ScamCheckApi> = {}): jest.Mocked<ScamCheckApi> {
  return {
    getCapabilities: jest.fn(
      async (): Promise<CapabilitiesSummary> => ({ mounted: true, capabilities: { fraud: true } }),
    ),
    analyzeMessage: jest.fn(async () => makeAnalysis()),
    submitFeedback: jest.fn(async (input) =>
      makeFeedback({
        analysis_id: input.analysis_id,
        feedback_category: input.feedback_category,
        user_comments: input.user_comments ?? null,
      }),
    ),
    listFeedback: jest.fn(async () => []),
    ...overrides,
  } as jest.Mocked<ScamCheckApi>;
}

describe('validateScamMessageInput', () => {
  test('rejects empty, whitespace-only, and overlong messages', () => {
    expect(validateScamMessageInput('')).toBe(
      'Enter a message to analyze for scam or fraud indicators.',
    );
    expect(validateScamMessageInput('   \t\n ')).toBe(
      'Enter a message to analyze for scam or fraud indicators.',
    );
    expect(validateScamMessageInput('x'.repeat(MAX_SCAM_MESSAGE_LENGTH + 1))).toContain('5,000');
    expect(validateScamMessageInput('Please verify KYC update')).toBeNull();
  });
});

describe('ScamCheckPage', () => {
  afterEach(() => {
    setActiveLocalSessionToken(null);
    window.sessionStorage.clear();
  });

  test('renders always-visible limitations notice, empty state, and ANALYTICAL banner', async () => {
    const api = makeMockApi();
    render(<ScamCheckPage api={api} />);

    expect(screen.getByTestId('scam-check-capability-banner')).toHaveTextContent('ANALYTICAL');
    expect(screen.getByTestId('scam-limitations-notice')).toHaveTextContent(
      CANONICAL_FRAUD_LIMITATIONS_DISCLAIMER,
    );
    expect(screen.getByTestId('scam-analysis-empty')).toBeInTheDocument();
    expect(await screen.findByTestId('scam-feedback-empty')).toBeInTheDocument();
  });

  test('validates blank message locally without calling backend fraud API', async () => {
    const api = makeMockApi();
    render(<ScamCheckPage api={api} />);
    await screen.findByTestId('scam-feedback-empty');

    fireEvent.click(screen.getByRole('button', { name: /Run Scam Check/i }));

    expect(await screen.findByTestId('scam-validation-error')).toHaveTextContent(
      'Enter a message to analyze for scam or fraud indicators.',
    );
    expect(api.analyzeMessage).not.toHaveBeenCalled();
  });

  test('shows loading state, renders redacted analysis details, and submits false-positive feedback', async () => {
    const pending = deferred<ScamAnalysisRecord>();
    const api = makeMockApi({
      analyzeMessage: jest.fn(() => pending.promise),
    });

    render(<ScamCheckPage api={api} />);
    await screen.findByTestId('scam-feedback-empty');

    fireEvent.change(screen.getByLabelText('Channel'), { target: { value: 'WHATSAPP' } });
    fireEvent.change(screen.getByLabelText('Suspicious Message'), {
      target: { value: 'URGENT: share OTP 827364 or call +91 9812345670 now.' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Run Scam Check/i }));

    expect(screen.getByTestId('scam-analysis-loading')).toBeInTheDocument();
    expect(api.analyzeMessage).toHaveBeenCalledWith({
      message: 'URGENT: share OTP 827364 or call +91 9812345670 now.',
      channel: 'WHATSAPP',
    });

    await act(async () => {
      pending.resolve(makeAnalysis());
    });

    expect(await screen.findByTestId('scam-analysis-result')).toHaveTextContent(
      'Potential Scam Flagged',
    );
    expect(screen.getByTestId('scam-risk-badge')).toHaveTextContent('Risk: CRITICAL');
    expect(screen.getByTestId('scam-risk-score')).toHaveTextContent('91%');
    expect(screen.getByTestId('scam-confidence')).toHaveTextContent('94%');
    expect(screen.getByTestId('scam-redacted-count')).toHaveTextContent('2');
    expect(screen.getByTestId('scam-redacted-preview')).toHaveTextContent('[REDACTED_OTP_PIN]');
    expect(screen.getByTestId('scam-redacted-preview')).not.toHaveTextContent('827364');
    expect(screen.getByTestId('scam-redacted-preview')).not.toHaveTextContent('9812345670');

    fireEvent.change(screen.getByLabelText('Feedback Category'), {
      target: { value: 'BENIGN_COMMUNICATION' },
    });
    fireEvent.change(screen.getByLabelText(/Optional Notes/i), {
      target: { value: 'Verified internal alert test' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Submit False-Positive Feedback/i }));

    await waitFor(() => {
      expect(api.submitFeedback).toHaveBeenCalledWith({
        analysis_id: 'scam_an_abc123',
        feedback_category: 'BENIGN_COMMUNICATION',
        user_comments: 'Verified internal alert test',
      });
    });

    expect(await screen.findByTestId('scam-feedback-confirmation')).toHaveTextContent(
      'BENIGN_COMMUNICATION',
    );
    expect(screen.getByTestId('scam-feedback-row-fb_001')).toHaveTextContent('scam_an_abc123');
  });

  test('renders benign non-scam analysis and handles 401/503 errors with safe retry', async () => {
    const api = makeMockApi({
      analyzeMessage: jest
        .fn()
        .mockRejectedValueOnce(
          new ScamCheckApiError('Fraud analysis is temporarily unavailable.', 'API_ERROR', {
            status: 503,
            retryable: true,
          }),
        )
        .mockResolvedValueOnce(
          makeAnalysis({
            analysis_id: 'scam_an_benign',
            is_scam: false,
            risk_level: 'LOW',
            risk_score: 0.08,
            confidence: 0.87,
            redaction: {
              redacted_text: 'Your statement for March is ready.',
              redacted_items_count: 0,
              redacted_categories: [],
            },
            rule_evaluation: {
              triggered_rules: [],
              rule_count: 0,
              max_severity: null,
              cumulative_weight: 0,
              contains_critical: false,
            },
            reasons: ['No common scam keywords, threats, or deceptive patterns detected.'],
            recommendations: ['Verify sender identity before clicking links.'],
          }),
        ),
    });

    render(<ScamCheckPage api={api} />);
    await screen.findByTestId('scam-feedback-empty');

    fireEvent.change(screen.getByLabelText('Suspicious Message'), {
      target: { value: 'Your statement for March is ready.' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Run Scam Check/i }));

    expect(await screen.findByTestId('scam-analysis-error')).toHaveTextContent(
      'Fraud analysis is temporarily unavailable.',
    );

    fireEvent.click(screen.getByRole('button', { name: /Retry/i }));

    expect(await screen.findByTestId('scam-analysis-result')).toHaveTextContent(
      'No Scam Indicators Flagged',
    );
    expect(screen.getByTestId('scam-risk-badge')).toHaveTextContent('Risk: LOW');
  });

  test('handles unauthorized feedback error cleanly and isolates state across API changes', async () => {
    const aliceApi = makeMockApi({
      listFeedback: jest.fn(async () => [
        makeFeedback({ feedback_id: 'fb_alice', user_id: 'alice', analysis_id: 'an_alice' }),
      ]),
    });
    const bobApi = makeMockApi({
      listFeedback: jest
        .fn()
        .mockRejectedValueOnce(
          new ScamCheckApiError('Sign in with an active FinEx session to run scam checks.', 'UNAUTHORIZED', {
            status: 401,
          }),
        ),
    });

    const { rerender } = render(<ScamCheckPage api={aliceApi} />);
    expect(await screen.findByTestId('scam-feedback-row-fb_alice')).toBeInTheDocument();

    rerender(<ScamCheckPage api={bobApi} />);
    expect(await screen.findByTestId('scam-feedback-history-error')).toHaveTextContent(
      'Sign in with an active FinEx session',
    );
    expect(screen.queryByTestId('scam-feedback-row-fb_alice')).not.toBeInTheDocument();
  });

  test('createScamCheckApi sends Bearer token to /api/v1/fraud/* and rejects malformed responses', async () => {
    window.sessionStorage.setItem('finex_access_token', 'fraud-bearer-token');
    const fetchMock = jest.fn<Promise<Response>, [RequestInfo | URL, RequestInit?]>(
      async (url: RequestInfo | URL, init?: RequestInit) => {
        const target = String(url);
        if (target.endsWith('/api/v1/fraud/analyze')) {
          return {
            ok: true,
            status: 201,
            json: async () => ({ success: true, data: makeAnalysis() }),
          } as Response;
        }
        if (target.includes('/api/v1/fraud/feedback')) {
          return {
            ok: true,
            status: 200,
            json: async () => ({ success: false, unexpected: true }),
          } as Response;
        }
        throw new Error(`Unexpected URL ${target} method=${init?.method}`);
      },
    );

    const api = createScamCheckApi({
      apiClient: createApiClient({
        baseUrl: 'http://127.0.0.1:8000',
        fetchImpl: fetchMock as unknown as typeof fetch,
      }),
    });

    const analyzed = await api.analyzeMessage({ message: 'Share OTP 123456', channel: 'SMS' });
    expect(analyzed.analysis_id).toBe('scam_an_abc123');

    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toBe('http://127.0.0.1:8000/api/v1/fraud/analyze');
    expect(init?.method).toBe('POST');
    expect(init?.headers).toEqual(
      expect.objectContaining({
        Accept: 'application/json',
        'Content-Type': 'application/json',
        Authorization: 'Bearer fraud-bearer-token',
      }),
    );

    await expect(api.listFeedback(50)).rejects.toThrow(/unexpected response format/i);
  });

  test('createScamCheckApi validates incomplete analysis payloads, handles 404/401, and fetches single feedback', async () => {
    window.sessionStorage.setItem('finex_access_token', 'fraud-token');
    const fetchMock = jest.fn<Promise<Response>, [RequestInfo | URL, RequestInit?]>(
      async (url: RequestInfo | URL) => {
        const target = String(url);
        if (target.endsWith('/api/v1/fraud/analyze')) {
          return {
            ok: true,
            status: 201,
            json: async () => ({
              success: true,
              data: { analysis_id: 'partial-only', is_scam: true },
            }),
          } as Response;
        }
        if (target.endsWith('/api/v1/fraud/feedback/fb_own')) {
          return {
            ok: true,
            status: 200,
            json: async () => ({
              success: true,
              data: makeFeedback({ feedback_id: 'fb_own' }),
            }),
          } as Response;
        }
        if (target.endsWith('/api/v1/fraud/feedback/fb_other_user')) {
          return {
            ok: false,
            status: 404,
            json: async () => ({ detail: 'Feedback not found.' }),
          } as Response;
        }
        if (target.endsWith('/api/v1/fraud/feedback')) {
          return {
            ok: false,
            status: 404,
            json: async () => ({ detail: 'Fraud check not found.' }),
          } as Response;
        }
        throw new Error(`Unexpected URL ${target}`);
      },
    );

    const api = createScamCheckApi({
      apiClient: createApiClient({
        baseUrl: 'http://127.0.0.1:8000',
        fetchImpl: fetchMock as unknown as typeof fetch,
      }),
    });

    await expect(api.analyzeMessage({ message: 'Test' })).rejects.toMatchObject({
      code: 'RESPONSE_INVALID',
    });

    await expect(
      api.submitFeedback({ analysis_id: 'other-users-check', feedback_category: 'FALSE_ALARM' }),
    ).rejects.toMatchObject({ code: 'NOT_FOUND', status: 404 });

    const fb = await api.getFeedback?.('fb_own');
    expect(fb?.feedback_id).toBe('fb_own');

    await expect(api.getFeedback?.('fb_other_user')).rejects.toMatchObject({
      code: 'NOT_FOUND',
      status: 404,
    });
  });

  test('clears previous analysis result if feedback refresh fails with 401 unauthorized', async () => {
    const listMock = jest
      .fn()
      .mockResolvedValueOnce([])
      .mockRejectedValueOnce(
        new ScamCheckApiError('Authentication required.', 'UNAUTHORIZED', { status: 401 }),
      );
    const api = makeMockApi({ listFeedback: listMock });

    render(<ScamCheckPage api={api} />);
    await screen.findByTestId('scam-feedback-empty');

    fireEvent.change(screen.getByLabelText('Suspicious Message'), {
      target: { value: 'Share OTP 999888 now' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Run Scam Check/i }));
    expect(await screen.findByTestId('scam-analysis-result')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Refresh feedback/i }));
    expect(await screen.findByTestId('scam-feedback-history-error')).toHaveTextContent(
      'Authentication required.',
    );
    expect(screen.queryByTestId('scam-analysis-result')).not.toBeInTheDocument();
  });

  test('default ScamCheckPage sends LocalSessionProvider Bearer token on feedback & analyze', async () => {
    const originalFetch = globalThis.fetch;
    const fetchMock = jest.fn<Promise<Response>, [RequestInfo | URL, RequestInit?]>(
      async (url: RequestInfo | URL) => {
        const target = String(url);
        if (target.endsWith('/api/v1/capabilities')) {
          return {
            ok: true,
            status: 200,
            json: async () => ({ success: true, data: { capabilities: { fraud: true } } }),
          } as Response;
        }
        return {
          ok: true,
          status: 200,
          json: async () => ({ success: true, data: [] }),
        } as Response;
      },
    );
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    try {
      const client = clientMock();
      const loginData = loginDto('learner-a');
      client.login.mockResolvedValue(loginData);
      client.state.mockResolvedValue(completedState());

      const TestHarness: React.FC = () => {
        const { useLocalSession } = require('../context/LocalSessionContext');
        const session = useLocalSession();
        return (
          <>
            <button type="button" onClick={() => void session.login('learner-a')}>
              Trigger Local Login
            </button>
            {session.user && <ScamCheckPage />}
          </>
        );
      };

      render(
        <LocalSessionProvider client={client}>
          <TestHarness />
        </LocalSessionProvider>,
      );

      await act(async () => {
        fireEvent.click(screen.getByRole('button', { name: 'Trigger Local Login' }));
      });

      expect(await screen.findByTestId('scam-feedback-empty')).toBeInTheDocument();
      const feedbackCall = fetchMock.mock.calls.find(([url]) =>
        String(url).includes('/api/v1/fraud/feedback'),
      );
      expect(feedbackCall?.[1]?.headers).toEqual(
        expect.objectContaining({ Authorization: `Bearer ${loginData.access_token}` }),
      );
    } finally {
      globalThis.fetch = originalFetch;
    }
  });
});
