import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

// Simple hard‑coded quiz catalogue – in a real app this would come from an API.
interface QuizInfo {
  id: string;
  title: string;
  description: string;
}

const QUIZZES: QuizInfo[] = [
  { id: 'budget', title: 'Budget Basics', description: 'Learn how to build a personal budget.' },
  { id: 'risk', title: 'Risk Profiling', description: 'Understand your risk tolerance.' },
  { id: 'tax', title: 'Tax Essentials', description: 'Key concepts for tax‑efficient investing.' },
];

export const LearningPage: React.FC = () => {
  const { user } = useAuth();
  const storageKey = user ? `learningProgress_${user.uid}` : 'learningProgress_guest';
  const [completed, setCompleted] = useState<string[]>([]);

  // Load progress from localStorage on mount.
  useEffect(() => {
    const stored = localStorage.getItem(storageKey);
    if (stored) {
      try {
        setCompleted(JSON.parse(stored));
      } catch {
        // ignore malformed data
        setCompleted([]);
      }
    }
  }, [storageKey]);

  const total = QUIZZES.length;
  const done = completed.length;
  const progress = total === 0 ? 0 : Math.round((done / total) * 100);

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '24px' }}>
        <h2 style={{ fontSize: '1.75rem', color: '#ffffff' }}>Learning Hub</h2>
        <span className="badge badge-info">Progress: {progress}% ({done}/{total})</span>
      </div>

      <div className="glass-card" style={{ padding: '28px' }}>
        <h3 style={{ fontSize: '1.2rem', color: '#ffffff', marginBottom: '16px' }}>Available Quizzes</h3>
        <ul style={{ listStyle: 'none', padding: 0 }}>
          {QUIZZES.map((q) => (
            <li key={q.id} style={{ marginBottom: '12px' }}>
              <Link
                to={`/quiz/${q.id}`}
                style={{
                  display: 'block',
                  padding: '12px 16px',
                  borderRadius: '8px',
                  background: completed.includes(q.id) ? 'rgba(16,185,129,0.15)' : 'rgba(255,255,255,0.03)',
                  border: completed.includes(q.id) ? '1px solid #10b981' : '1px solid var(--border-glass)',
                  color: '#ffffff',
                  textDecoration: 'none',
                }}
              >
                <div style={{ fontWeight: 600 }}>{q.title}</div>
                <div style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>{q.description}</div>
                {completed.includes(q.id) && (
                  <div style={{ fontSize: '0.75rem', color: '#10b981', marginTop: '4px' }}>Completed</div>
                )}
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
};
