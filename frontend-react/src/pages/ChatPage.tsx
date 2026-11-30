import React, { useCallback, useEffect, useState } from 'react';
import { Bot, Send, BookOpen, AlertCircle, Loader2, History, ChevronRight } from 'lucide-react';
import { finexApiClient } from '../services/apiClient';
import { getActivePlatformBearerToken } from '../services/platformApi';
import { useAuth } from '../context/AuthContext';

interface Citation {
  chunk_id?: string;
  source_title: string;
  section?: string;
  page?: string;
  doc_date?: string;
  excerpt?: string;
}

interface Message {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  citations?: Citation[];
  isRefusal?: boolean;
  isFallback?: boolean;
  disclaimer?: string;
}

interface ConversationSummary {
  conversation_id: string;
  title: string;
  message_count: number;
  updated_at: string;
}

export const ChatPage: React.FC = () => {
  const { user: authUser, isAuthenticated } = useAuth();
  const activeUserName =
    isAuthenticated && authUser?.displayName ? authUser.displayName : 'Investor';

  const [messages, setMessages] = useState<Message[]>([
    {
      id: '1',
      role: 'assistant',
      content: `Hello ${activeUserName}! I am your FinEx Grounded AI Assistant. Ask me any question about portfolio diversification, risk profiling, market terms, or financial goals.`,
      citations: [{ source_title: 'FinEx Investment Curriculum', section: 'Core Principles' }],
    },
  ]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [history, setHistory] = useState<ConversationSummary[]>([]);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [historyError, setHistoryError] = useState('');
  const [conversationId, setConversationId] = useState<string | undefined>();
  const [requestError, setRequestError] = useState('');

  const loadHistory = useCallback(async () => {
    setHistoryLoading(true);
    setHistoryError('');
    try {
      const token = getActivePlatformBearerToken();
      const response = await finexApiClient.request('/api/v1/ai/conversations?limit=20', {
        ...(token ? { accessToken: token } : {}),
      });
      if (!response.ok) throw new Error(`Server returned ${response.status}`);
      const result = await response.json();
      setHistory(Array.isArray(result.data) ? result.data : []);
    } catch {
      setHistoryError('Conversation history is temporarily unavailable.');
    } finally {
      setHistoryLoading(false);
    }
  }, []);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  const loadConversation = async (id: string) => {
    setRequestError('');
    setLoading(true);
    try {
      const token = getActivePlatformBearerToken();
      const response = await finexApiClient.request(`/api/v1/ai/conversations/${encodeURIComponent(id)}`, {
        ...(token ? { accessToken: token } : {}),
      });
      if (!response.ok) throw new Error(`Server returned ${response.status}`);
      const result = await response.json();
      const conversation = result.data;
      setConversationId(id);
      setMessages(
        (conversation.messages || []).map((message: {
          message_id: string;
          role: 'user' | 'assistant';
          content: string;
          metadata?: {
            citations?: Citation[];
            intent?: string;
            safe_fallback_used?: boolean;
            limitations_disclaimer?: string;
          };
        }) => ({
          id: message.message_id,
          role: message.role,
          content: message.content,
          citations: message.metadata?.citations,
          isRefusal: message.metadata?.intent === 'REFUSAL_FINANCIAL_ADVICE',
          isFallback: message.metadata?.safe_fallback_used === true,
          disclaimer: message.metadata?.limitations_disclaimer,
        })),
      );
    } catch {
      setRequestError('Unable to load that conversation. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  const handleSend = async () => {
    const trimmed = input.trim();
    if (!trimmed || loading) return;

    const userMsg: Message = {
      id: Date.now().toString(),
      role: 'user',
      content: trimmed,
    };

    setMessages((prev) => [...prev, userMsg]);
    setInput('');
    setLoading(true);
    setRequestError('');

    try {
      const token = getActivePlatformBearerToken();
      const response = await finexApiClient.request('/api/v1/ai/chat', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          message: trimmed,
          ...(conversationId ? { conversation_id: conversationId } : {}),
        }),
        ...(token ? { accessToken: token } : {}),
      });

      if (!response.ok) {
        throw new Error(`Server returned ${response.status}`);
      }

      const result = await response.json();
      const aiData = result.data;
      setConversationId(aiData.conversation_id);

      const botReply: Message = {
        id: (Date.now() + 1).toString(),
        role: 'assistant',
        content: aiData.answer_text,
        citations: aiData.citations,
        isRefusal: aiData.intent === 'REFUSAL_FINANCIAL_ADVICE',
        isFallback: aiData.safe_fallback_used === true,
        disclaimer: aiData.limitations_disclaimer,
      };

      setMessages((prev) => [...prev, botReply]);
      await loadHistory();
    } catch {
      setRequestError('The AI service is unavailable. A safe educational fallback was shown.');
      const fallbackReply: Message = {
        id: (Date.now() + 1).toString(),
        role: 'assistant',
        content:
          'Educational guidance: Portfolio risk and asset allocation are computed deterministically. Spreading capital across diverse asset classes helps manage market volatility while building long-term financial rhythm.',
        citations: [{ source_title: 'FinEx Curriculum v1', section: 'Asset Allocation' }],
        isFallback: true,
        disclaimer: 'Safe educational fallback: AI provider unavailable. Not personalized financial advice.',
      };
      setMessages((prev) => [...prev, fallbackReply]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', minHeight: '560px' }}>
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: '12px',
          marginBottom: '20px',
        }}
      >
        <div>
          <p className="local-eyebrow">LEARN &amp; EXPLORE</p>
          <h2 style={{ fontSize: '1.9rem', color: 'var(--color-text)' }}>
            AI Research Assistant (RAG)
          </h2>
          <p style={{ color: 'var(--color-text-muted)', fontSize: '0.95rem' }}>
            Citation-grounded educational financial intelligence for {activeUserName}
          </p>
        </div>
        <span className="badge badge-info">Grounded RAG</span>
      </div>

      {/* Chat Conversation Container */}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '16px' }}>
        <div
          className="glass-card"
          style={{
            flex: '1 1 620px',
            padding: '24px',
            display: 'flex',
            flexDirection: 'column',
            overflow: 'hidden',
            minWidth: 0,
          }}
        >
        {requestError && (
          <div
            role="alert"
            style={{
              marginBottom: '12px',
              borderRadius: '10px',
              border: '1px solid #FDA29B',
              background: '#FEF3F2',
              color: '#B42318',
              padding: '10px 12px',
              fontSize: '0.82rem',
            }}
          >
            <AlertCircle size={14} style={{ marginRight: '6px', verticalAlign: 'middle' }} />
            {requestError}
          </div>
        )}
        <div
          style={{
            flex: 1,
            overflowY: 'auto',
            display: 'flex',
            flexDirection: 'column',
            gap: '16px',
            paddingRight: '8px',
            maxHeight: '420px',
          }}
        >
          {messages.map((msg) => (
            <div
              key={msg.id}
              style={{
                alignSelf: msg.role === 'user' ? 'flex-end' : 'flex-start',
                maxWidth: '78%',
                padding: '16px 20px',
                borderRadius: '18px',
                background:
                  msg.role === 'user'
                    ? 'var(--color-accent-coral)'
                    : msg.isRefusal
                      ? '#FEF3F2'
                      : 'var(--color-surface-elevated)',
                border:
                  msg.role === 'user'
                    ? 'none'
                    : msg.isRefusal
                      ? '1px solid #FDA29B'
                      : '1px solid var(--color-surface-divider)',
                color: msg.role === 'user' ? '#FFFFFF' : 'var(--color-text)',
                boxShadow: '0 4px 14px rgba(24, 44, 49, 0.05)',
              }}
            >
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '8px',
                  marginBottom: '6px',
                  fontSize: '0.76rem',
                  fontWeight: 700,
                  color:
                    msg.role === 'user' ? 'rgba(255,255,255,0.9)' : 'var(--color-text-muted)',
                }}
              >
                {msg.role === 'user' ? (
                  `You (${activeUserName})`
                ) : (
                  <span
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: '4px',
                      color: msg.isRefusal ? '#B42318' : 'var(--color-accent-violet)',
                    }}
                  >
                    <Bot size={14} /> finex* AI
                  </span>
                )}
              </div>
              <div style={{ fontSize: '0.96rem', lineHeight: 1.55 }}>{msg.content}</div>

              {msg.isFallback && (
                <div
                  role="status"
                  style={{
                    marginTop: '10px',
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: '6px',
                    borderRadius: '999px',
                    border: '1px solid #FDB022',
                    background: '#FFFAEB',
                    color: '#B54708',
                    padding: '5px 9px',
                    fontSize: '0.72rem',
                    fontWeight: 700,
                  }}
                >
                  <AlertCircle size={12} /> Fallback answer used
                </div>
              )}

              {msg.citations && msg.citations.length > 0 && (
                <div
                  style={{
                    marginTop: '10px',
                    paddingTop: '8px',
                    borderTop: '1px solid var(--color-surface-divider)',
                    fontSize: '0.76rem',
                    fontWeight: 600,
                    color: 'var(--color-accent-violet)',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '4px',
                  }}
                >
                  {msg.citations.map((c, idx) => (
                    <div key={idx} style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                      <BookOpen size={12} /> Citation: {c.source_title}{' '}
                      {c.section ? `— ${c.section}` : ''}
                    </div>
                  ))}
                </div>
              )}
              {msg.disclaimer && (
                <div
                  style={{
                    marginTop: '8px',
                    fontSize: '0.72rem',
                    color: 'var(--color-text-muted)',
                  }}
                >
                  {msg.disclaimer}
                </div>
              )}
            </div>
          ))}
          {loading && (
            <div
              style={{
                alignSelf: 'flex-start',
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
                color: 'var(--color-text-muted)',
                fontSize: '0.88rem',
              }}
            >
              <Loader2 size={16} /> finex* AI is thinking...
            </div>
          )}
        </div>

        {/* Input Bar */}
        <div style={{ marginTop: '20px', display: 'flex', flexWrap: 'wrap', gap: '12px' }}>
          <input
            type="text"
            placeholder="Ask AI about asset allocation, risk, diversification..."
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && handleSend()}
            disabled={loading}
            style={{
              flex: '1 1 260px',
              padding: '14px 18px',
              borderRadius: '999px',
              fontSize: '0.95rem',
            }}
          />
          <button onClick={handleSend} disabled={loading} className="btn-primary">
            {loading ? <Loader2 size={18} /> : <Send size={18} />} Send
          </button>
        </div>

        <div
          style={{
            marginTop: '12px',
            fontSize: '0.75rem',
            color: 'var(--color-text-muted)',
            display: 'flex',
            alignItems: 'center',
            gap: '6px',
          }}
        >
          <AlertCircle size={13} /> AI responses provide educational decision support, not
          guaranteed financial advice.
        </div>
      </div>
        <aside
          className="glass-card"
          style={{ flex: '1 1 280px', maxWidth: '280px', padding: '18px', maxHeight: '520px', overflowY: 'auto' }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '10px' }}>
            <BookOpen size={16} />
            <h3 style={{ margin: 0, fontSize: '1rem' }}>Citations panel</h3>
          </div>
          {messages
            .slice()
            .reverse()
            .find((message) => message.role === 'assistant' && message.citations?.length)
            ?.citations?.map((citation, index) => (
              <div
                key={`${citation.chunk_id || citation.source_title}-${index}`}
                style={{
                  marginBottom: '8px',
                  borderRadius: '8px',
                  border: '1px solid var(--color-surface-divider)',
                  padding: '9px',
                  fontSize: '0.78rem',
                }}
              >
                <strong>{citation.source_title}</strong>
                {citation.section && (
                  <div style={{ color: 'var(--color-text-muted)', marginTop: '3px' }}>
                    {citation.section}
                  </div>
                )}
                {citation.excerpt && (
                  <div style={{ color: 'var(--color-text-muted)', marginTop: '5px', lineHeight: 1.4 }}>
                    {citation.excerpt}
                  </div>
                )}
              </div>
            )) || (
              <div style={{ color: 'var(--color-text-muted)', fontSize: '0.82rem', marginBottom: '14px' }}>
                No citations for the latest answer.
              </div>
            )}
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '14px' }}>
            <History size={16} />
            <h3 style={{ margin: 0, fontSize: '1rem' }}>Conversation history</h3>
          </div>
          {historyLoading && (
            <div style={{ color: 'var(--color-text-muted)', fontSize: '0.82rem' }}>
              Loading conversations...
            </div>
          )}
          {!historyLoading && historyError && (
            <div role="status" style={{ color: '#B42318', fontSize: '0.82rem' }}>
              {historyError}
            </div>
          )}
          {!historyLoading && !historyError && history.length === 0 && (
            <div style={{ color: 'var(--color-text-muted)', fontSize: '0.82rem' }}>
              No saved conversations yet.
            </div>
          )}
          {!historyLoading && history.map((item) => (
            <button
              key={item.conversation_id}
              type="button"
              onClick={() => loadConversation(item.conversation_id)}
              style={{
                width: '100%',
                border: '1px solid var(--color-surface-divider)',
                borderRadius: '10px',
                background:
                  conversationId === item.conversation_id
                    ? 'var(--color-surface-elevated)'
                    : 'transparent',
                color: 'var(--color-text)',
                marginBottom: '8px',
                padding: '10px',
                textAlign: 'left',
                cursor: 'pointer',
              }}
              aria-label={`Open conversation ${item.title}`}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: '6px' }}>
                <span style={{ fontSize: '0.82rem', fontWeight: 700 }}>{item.title}</span>
                <ChevronRight size={14} />
              </div>
              <span style={{ color: 'var(--color-text-muted)', fontSize: '0.72rem' }}>
                {item.message_count} messages
              </span>
            </button>
          ))}
        </aside>
      </div>
    </div>
  );
};
