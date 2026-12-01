import React, { useEffect, useState } from 'react';
import { AlertCircle, Loader2 } from 'lucide-react';
import { Link } from 'react-router-dom';
import {
  LearningModule,
  LearningProgress,
  learningApi,
} from '../services/learningApi';

export const LearningPage: React.FC = () => {
  const [modules, setModules] = useState<LearningModule[]>([]);
  const [progress, setProgress] = useState<LearningProgress | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadLearning = async () => {
    setLoading(true);
    setError('');
    try {
      const [moduleRows, progressRow] = await Promise.all([
        learningApi.listModules(),
        learningApi.getProgress(),
      ]);
      setModules(moduleRows);
      setProgress(progressRow);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to load learning progress.');
      setModules([]);
      setProgress(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadLearning();
  }, []);

  const completeLesson = async (lessonId: string) => {
    setError('');
    try {
      await learningApi.completeLesson(lessonId);
      await loadLearning();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to save lesson progress.');
    }
  };

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '24px', flexWrap: 'wrap', gap: '12px' }}>
        <div>
          <p className="local-eyebrow">EDUCATIONAL</p>
          <h2 style={{ fontSize: '1.75rem', color: 'var(--color-text)', margin: 0 }}>Learning Hub</h2>
        </div>
        {!loading && progress && (
          <span className="badge badge-info">
            Progress: {progress.progress_percent}% ({progress.completed_lessons}/{progress.total_lessons})
          </span>
        )}
      </div>

      {loading && (
        <div className="glass-card" role="status" style={{ padding: '28px' }}>
          <Loader2 size={18} style={{ verticalAlign: 'middle', marginRight: '8px' }} />
          Loading learning modules...
        </div>
      )}

      {!loading && error && (
        <div className="glass-card" role="alert" style={{ padding: '20px', color: '#B42318', marginBottom: '16px' }}>
          <AlertCircle size={16} style={{ verticalAlign: 'middle', marginRight: '8px' }} />
          {error}
          <button type="button" className="btn-secondary" style={{ marginLeft: '12px' }} onClick={() => void loadLearning()}>
            Retry
          </button>
        </div>
      )}

      {!loading && !error && modules.length === 0 && (
        <div className="glass-card" style={{ padding: '28px', color: 'var(--color-text-muted)' }}>
          No learning modules are available yet.
        </div>
      )}

      {!loading && !error && modules.map((module) => (
        <section className="glass-card" key={module.module_id} style={{ padding: '24px', marginBottom: '16px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', gap: '12px', flexWrap: 'wrap' }}>
            <div>
              <h3 style={{ marginTop: 0, color: 'var(--color-text)' }}>{module.title}</h3>
              <p style={{ color: 'var(--color-text-muted)', marginTop: '4px' }}>{module.description}</p>
            </div>
            <span className="badge badge-info">{module.progress_percent}% complete</span>
          </div>

          {module.lessons.length === 0 ? (
            <p style={{ color: 'var(--color-text-muted)' }}>No lessons in this module.</p>
          ) : (
            <ul style={{ listStyle: 'none', padding: 0, marginBottom: 0 }}>
              {module.lessons.map((lesson) => (
                <li key={lesson.lesson_id} style={{ borderTop: '1px solid var(--color-surface-divider)', padding: '14px 0' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: '12px', flexWrap: 'wrap' }}>
                    <div>
                      <strong style={{ color: 'var(--color-text)' }}>{lesson.title}</strong>
                      <div style={{ color: 'var(--color-text-muted)', fontSize: '0.85rem', marginTop: '4px' }}>
                        {lesson.summary} · {lesson.estimated_minutes} min
                      </div>
                    </div>
                    <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
                      {lesson.is_completed ? (
                        <span className="badge badge-success">Completed</span>
                      ) : (
                        <button type="button" className="btn-secondary" onClick={() => void completeLesson(lesson.lesson_id)}>
                          Mark lesson complete
                        </button>
                      )}
                      {lesson.quiz_id && (
                        <Link className="btn-primary" to={`/quiz/${encodeURIComponent(lesson.quiz_id)}`}>
                          Open quiz
                        </Link>
                      )}
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      ))}
    </div>
  );
};
