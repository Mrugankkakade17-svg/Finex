import React, { useEffect, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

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

export const QuizPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { user } = useAuth();
  const storageKey = user ? `learningProgress_${user.uid}` : 'learningProgress_guest';
  const [completed, setCompleted] = useState<string[]>([]);

  useEffect(() => {
    const stored = localStorage.getItem(storageKey);
    if (stored) {
      try {
        setCompleted(JSON.parse(stored));
      } catch {
        setCompleted([]);
      }
    }
  }, [storageKey]);

  const quiz = QUIZZES.find((q) => q.id === id);

  if (!quiz) {
    return <div>Quiz not found.</div>;
  }

  const handleComplete = () => {
    if (!completed.includes(quiz.id)) {
      const updated = [...completed, quiz.id];
      setCompleted(updated);
      localStorage.setItem(storageKey, JSON.stringify(updated));
    }
    // after marking complete, go back to learning hub
    navigate('/learning');
  };

  const isCompleted = completed.includes(quiz.id);

  return (
    <div>
      <h2 style={{ fontSize: '1.75rem', color: '#ffffff' }}>{quiz.title}</h2>
      <p style={{ color: '#ffffff' }}>{quiz.description}</p>
      {/* Placeholder for actual quiz content */}
      <div style={{ margin: '24px 0', padding: '20px', background: 'rgba(255,255,255,0.03)', borderRadius: '8px' }}>
        <p style={{ color: '#ffffff' }}><em>Quiz content goes here.</em></p>
      </div>
      {isCompleted ? (
        <div style={{ color: '#10b981' }}>You have already completed this quiz.</div>
      ) : (
        <button
          onClick={handleComplete}
          style={{
            padding: '10px 20px',
            background: '#10b981',
            border: 'none',
            borderRadius: '4px',
            color: '#ffffff',
            cursor: 'pointer',
          }}
        >
          Mark as Completed
        </button>
      )}
    </div>
  );
};
