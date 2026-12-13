'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

type InterviewQuestion = {
  question_id: string;
  category: string;
  question: string;
  time_limit_seconds: number;
};

type InterviewState = {
  candidate_name: string;
  job_title: string;
  status: string;
  consent_status: string;
  question: InterviewQuestion | null;
  progress: string;
};

export default function InterviewPage({ params }: { params: { token: string } }) {
  const { token } = params;
  const [consent, setConsent] = useState(false);
  const [question, setQuestion] = useState<InterviewQuestion | null>(null);
  const [answer, setAnswer] = useState('');
  const [progress, setProgress] = useState('');
  const [secondsLeft, setSecondsLeft] = useState(0);
  const [completed, setCompleted] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [sessionState, setSessionState] = useState<InterviewState | null>(null);
  const timeoutSubmitted = useRef(false);

  const applyState = useCallback((state: InterviewState) => {
    setSessionState(state);
    setQuestion(state.question);
    setProgress(state.progress || '');
    setCompleted(state.status === 'completed');
    setAnswer('');
    timeoutSubmitted.current = false;
    if (state.question) {
      setSecondsLeft(state.question.time_limit_seconds || 180);
    }
  }, []);

  useEffect(() => {
    fetch(`${API_BASE_URL}/api/interviews/public/${encodeURIComponent(token)}`)
      .then(async response => {
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail?.code || 'Invalid or expired interview link');
        applyState(data);
      })
      .catch(cause => setError(cause instanceof Error ? cause.message : 'Invalid or expired interview link'));
  }, [applyState, token]);

  const acceptConsent = async () => {
    setLoading(true);
    try {
      const response = await fetch(`${API_BASE_URL}/api/interviews/public/${encodeURIComponent(token)}/consent`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ accepted: true }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail?.code || 'Could not record consent');
      applyState(data);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Network error');
    } finally {
      setLoading(false);
    }
  };

  const startInterview = async () => {
    setLoading(true);
    try {
      const response = await fetch(`${API_BASE_URL}/api/interviews/public/${encodeURIComponent(token)}/start`, {
        method: 'POST',
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail?.code || 'Failed to start interview');
      applyState(data);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Network error');
    } finally {
      setLoading(false);
    }
  };

  const submitAnswer = useCallback(async (timedOut = false) => {
    if (!question || loading || (timedOut && timeoutSubmitted.current)) return;
    if (timedOut) timeoutSubmitted.current = true;
    setLoading(true);
    try {
      const response = await fetch(`${API_BASE_URL}/api/interviews/public/${encodeURIComponent(token)}/answer`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          question_id: question.question_id,
          answer: timedOut ? '' : answer,
          timed_out: timedOut,
        }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail?.code || 'Failed to submit answer');
      applyState(data);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Network error');
    } finally {
      setLoading(false);
    }
  }, [answer, applyState, loading, question, token]);

  useEffect(() => {
    if (!question || completed || loading) return;
    const timer = window.setInterval(() => {
      setSecondsLeft(value => Math.max(0, value - 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [completed, loading, question]);

  useEffect(() => {
    if (question && secondsLeft === 0 && !loading) {
      void submitAnswer(true);
    }
  }, [loading, question, secondsLeft, submitAnswer]);

  if (error) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-950">
        <p className="text-center text-xl text-red-400">{error}</p>
      </div>
    );
  }

  if (completed) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-950">
        <div className="text-center">
          <h1 className="text-3xl font-bold text-emerald-400">Interview Complete</h1>
          <p className="mt-2 text-slate-400">Thank you. Your responses have been recorded for human review.</p>
        </div>
      </div>
    );
  }

  if (sessionState?.consent_status === 'pending') {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-950">
        <div className="max-w-md rounded-2xl border border-white/10 bg-slate-900 p-8">
          <h1 className="text-2xl font-bold text-white">AI-Assisted Interview</h1>
          <p className="mt-2 text-slate-400">{sessionState.candidate_name} — {sessionState.job_title}</p>
          <div className="mt-6 rounded-lg bg-slate-800/50 p-4 text-sm text-slate-300">
            <p className="font-medium">Consent</p>
            <p className="mt-2">Your answers will be recorded and analyzed to prepare a screening report for human review.</p>
          </div>
          <label className="mt-4 flex items-center gap-2 text-sm text-slate-300">
            <input type="checkbox" checked={consent} onChange={event => setConsent(event.target.checked)} />
            I consent to this AI-assisted interview
          </label>
          <button
            onClick={acceptConsent}
            disabled={!consent || loading}
            className="mt-6 w-full rounded-xl bg-indigo-600 px-4 py-3 font-medium text-white disabled:opacity-50"
          >
            {loading ? 'Recording consent...' : 'Continue'}
          </button>
        </div>
      </div>
    );
  }

  if (sessionState?.status === 'interview_ready') {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-950">
        <div className="max-w-md rounded-2xl border border-white/10 bg-slate-900 p-8 text-center">
          <h1 className="text-2xl font-bold text-white">Ready to begin?</h1>
          <p className="mt-2 text-slate-400">{sessionState.job_title}</p>
          <button
            onClick={startInterview}
            disabled={loading}
            className="mt-6 w-full rounded-xl bg-indigo-600 px-4 py-3 font-medium text-white disabled:opacity-50"
          >
            {loading ? 'Starting...' : 'Begin Interview'}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-950">
      <div className="w-full max-w-2xl rounded-2xl border border-white/10 bg-slate-900 p-8">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-semibold text-white">Interview in Progress</h2>
          <span className="text-sm text-slate-400">{progress} · {secondsLeft}s</span>
        </div>
        <div className="mb-6 h-2 rounded-full bg-slate-800">
          <div
            className="h-2 rounded-full bg-indigo-500 transition-all"
            style={{ width: progress ? `${(Number(progress.split('/')[0]) / Number(progress.split('/')[1])) * 100}%` : '0%' }}
          />
        </div>
        {question && (
          <div className="space-y-4">
            <div className="rounded-xl bg-slate-800/50 p-4">
              <p className="text-xs uppercase tracking-wider text-indigo-400">{question.category}</p>
              <p className="mt-2 text-white">{question.question}</p>
            </div>
            <textarea
              value={answer}
              onChange={event => setAnswer(event.target.value)}
              placeholder="Type your answer here..."
              className="min-h-[120px] w-full rounded-xl border border-white/10 bg-slate-800/50 px-4 py-3 text-white"
            />
            <button
              onClick={() => void submitAnswer()}
              disabled={loading || !answer.trim()}
              className="w-full rounded-xl bg-indigo-600 px-4 py-3 font-medium text-white disabled:opacity-50"
            >
              {loading ? 'Submitting...' : 'Submit Answer'}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
