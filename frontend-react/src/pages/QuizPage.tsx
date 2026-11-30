import React, { useEffect, useState } from 'react';
import { AlertCircle, Loader2 } from 'lucide-react';
import { Link, useParams } from 'react-router-dom';
import {
  Quiz,
  QuizAttemptResult,
  learningApi,
} from '../services/learningApi';

export const QuizPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const [quiz, setQuiz] = useState<Quiz | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [result, setResult] = useState<QuizAttemptResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!id) {
      setError('Quiz identifier is missing.');
      setLoading(false);
      return;
    }
    let active = true;
    learningApi.getQuiz(id)
      .then((item) => {
        if (active) setQuiz(item);
      })
      .catch((requestError) => {
        if (active) setError(requestError instanceof Error ? requestError.message : 'Unable to load this quiz.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, [id]);

  const submit = async () => {
    if (!quiz || !id) return;
    const missing = quiz.questions.filter((question) => !answers[question.question_id]);
    if (missing.length > 0) {
      setError(`Answer all ${quiz.questions.length} questions before submitting.`);
      return;
    }
    setSubmitting(true);
    setError('');
    try {
      const attempt = await learningApi.submitQuiz(id, quiz.questions.map((question) => ({
        question_id: question.question_id,
        selected_option_id: answers[question.question_id],
      })));
      setResult(attempt);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to submit this quiz.');
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div className="glass-card" role="status" style={{ padding: '28px' }}>
        <Loader2 size={18} style={{ verticalAlign: 'middle', marginRight: '8px' }} />
        Loading quiz...
      </div>
    );
  }

  if (error && !quiz) {
    return (
      <div className="glass-card" role="alert" style={{ padding: '28px', color: '#B42318' }}>
        <AlertCircle size={16} style={{ verticalAlign: 'middle', marginRight: '8px' }} />
        {error}
        <div style={{ marginTop: '12px' }}>
          <Link className="btn-secondary" to="/learning">Back to Learning Hub</Link>
        </div>
      </div>
    );
  }

  if (!quiz) {
    return (
      <div className="glass-card" role="alert" style={{ padding: '28px' }}>
        Quiz not found.
      </div>
    );
  }

  return (
    <div>
      <p className="local-eyebrow">EDUCATIONAL QUIZ</p>
      <h2 style={{ color: 'var(--color-text)', marginTop: 0 }}>{quiz.title}</h2>

      {error && (
        <div role="alert" className="glass-card" style={{ padding: '12px 16px', color: '#B42318', marginBottom: '16px' }}>
          {error}
        </div>
      )}

      {result ? (
        <section className="glass-card" style={{ padding: '24px' }}>
          <h3 style={{ marginTop: 0 }}>Quiz result</h3>
          <p style={{ fontSize: '1.2rem', fontWeight: 700 }}>
            Score: {result.score}% ({result.correct_answers}/{result.total_questions})
          </p>
          <p style={{ color: result.passed ? '#027A48' : '#B54708' }}>
            {result.passed ? 'Passed' : 'Not passed'}
          </p>
          <div style={{ marginTop: '16px' }}>
            {result.results.map((item) => (
              <div key={item.question_id} style={{ padding: '8px 0', color: item.is_correct ? '#027A48' : '#B42318' }}>
                {item.is_correct ? 'Correct' : 'Incorrect'} — Selected {item.selected_option_id}
                {!item.is_correct && ` · Correct answer: ${item.correct_option_id}`}
              </div>
            ))}
          </div>
          <Link className="btn-primary" style={{ display: 'inline-block', marginTop: '16px' }} to="/learning">
            Back to Learning Hub
          </Link>
        </section>
      ) : (
        <section className="glass-card" style={{ padding: '24px' }}>
          {quiz.questions.map((question, index) => (
            <fieldset key={question.question_id} style={{ border: 0, borderBottom: '1px solid var(--color-surface-divider)', padding: '0 0 18px', marginBottom: '18px' }}>
              <legend style={{ fontWeight: 700, color: 'var(--color-text)', marginBottom: '10px' }}>
                {index + 1}. {question.prompt}
              </legend>
              {question.options.map((option) => (
                <label key={option.option_id} style={{ display: 'block', margin: '8px 0', color: 'var(--color-text)' }}>
                  <input
                    type="radio"
                    name={question.question_id}
                    value={option.option_id}
                    checked={answers[question.question_id] === option.option_id}
                    onChange={() => setAnswers((current) => ({
                      ...current,
                      [question.question_id]: option.option_id,
                    }))}
                  />{' '}
                  {option.text}
                </label>
              ))}
            </fieldset>
          ))}
          <button type="button" className="btn-primary" disabled={submitting} onClick={() => void submit()}>
            {submitting ? 'Submitting...' : 'Submit Quiz'}
          </button>
        </section>
      )}
    </div>
  );
};
