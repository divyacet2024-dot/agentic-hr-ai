'use client';

import { useEffect, useState } from 'react';
import { workflowManager, WorkflowStep, WorkflowState, WorkflowStepStatus } from '../conversation/WorkflowManager';

type WorkflowProgressProps = {
  onConfirm: (payload: {
    candidate_emails: string[];
    candidate_phones: { name: string; phone: string }[];
    interview_date: string;
    interview_time: string;
    meeting_link: string;
    job_title: string;
  }) => void;
  onReset: () => void;
  jobTitle: string;
};

export default function WorkflowProgress({ onConfirm, onReset, jobTitle }: WorkflowProgressProps) {
  const [state, setState] = useState<WorkflowState>(workflowManager.getState());
  const [userEmail, setUserEmail] = useState('');
  const [userPhone, setUserPhone] = useState('');
  const [interviewDate, setInterviewDate] = useState('2025-06-01');
  const [interviewTime, setInterviewTime] = useState('10:00');

  useEffect(() => {
    const unsub = workflowManager.subscribe(setState);
    return unsub;
  }, []);

const statusIcon = (status: WorkflowStepStatus, stepIndex: number) => {
    switch (status) {
      case 'done':
        return (
          <span className="flex h-8 w-8 items-center justify-center rounded-full bg-emerald-500/20 text-emerald-300">
            <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.5}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M4.5 12.75l6 6 9-13.5" />
            </svg>
          </span>
        );
      case 'running':
        return (
          <span className="flex h-8 w-8 items-center justify-center rounded-full bg-indigo-500/20">
            <svg className="h-4 w-4 animate-spin text-indigo-300" fill="none" viewBox="0 0 24 24">
              <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
              <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
            </svg>
          </span>
        );
      case 'error':
        return (
          <span className="flex h-8 w-8 items-center justify-center rounded-full bg-red-500/20 text-red-300">
            <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.5}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
            </svg>
          </span>
        );
      default:
        return (
          <span className="flex h-8 w-8 items-center justify-center rounded-full bg-slate-800 text-slate-500">
            <span className="text-xs font-semibold">{stepIndex}</span>
          </span>
        );
    }
  };

  const handleConfirm = () => {
    onConfirm({
      candidate_emails: userEmail ? [userEmail] : [],
      candidate_phones: userPhone ? [{ name: 'Selected Candidate', phone: userPhone }] : [],
      interview_date: interviewDate,
      interview_time: interviewTime,
      meeting_link: 'https://meet.google.com/recruitai',
      job_title: jobTitle,
    });
  };

  const phaseLabel = () => {
    switch (state.phase) {
      case 'idle':
        return 'Workflow will start automatically when the hiring brief is complete.';
      case 'running':
        return 'Running autonomous recruitment workflow...';
      case 'shortlist_ready':
        return `Shortlist ready — ${state.shortlist?.eligible_candidates ?? 0} eligible candidates found. Review and confirm below.`;
      case 'awaiting_confirmation':
        return `⏸ Workflow paused — ${state.shortlist?.eligible_candidates ?? 0} candidates shortlisted. Awaiting HR confirmation to proceed.`;
      case 'post_shortlist_running':
        return 'Executing post-shortlist actions...';
      case 'completed':
        return 'Workflow completed successfully.';
      case 'error':
        return `Error: ${state.error}`;
    }
  };

  return (
    <div className="rounded-[2rem] border border-white/10 bg-slate-900/80 p-6 shadow-glow backdrop-blur-xl">
      <div className="mb-4 flex items-center justify-between gap-4">
        <div>
          <p className="text-sm uppercase tracking-[0.2em] text-indigo-300/80">Workflow progress</p>
          <h3 className="mt-2 text-xl font-semibold text-white">Agentic pipeline</h3>
        </div>
        {state.phase !== 'idle' && (
          <button
            onClick={onReset}
            className="rounded-3xl border border-white/10 bg-slate-950/80 px-3 py-1.5 text-xs text-slate-400 transition hover:border-red-400/40 hover:text-red-300"
          >
            Reset
          </button>
        )}
      </div>

      <p className="mb-5 text-sm leading-6 text-slate-400">{phaseLabel()}</p>

      {/* Step list */}
      <div className="space-y-3">
        {state.steps.map((step) => (
          <div
            key={step.index}
            className={`rounded-3xl border p-4 transition ${
              step.status === 'done'
                ? 'border-emerald-500/20 bg-emerald-500/5'
                : step.status === 'running'
                ? 'border-indigo-500/30 bg-indigo-500/10 shadow-[0_0_0_1px_rgba(99,102,241,0.2)]'
                : step.status === 'error'
                ? 'border-red-500/20 bg-red-500/5'
                : 'border-white/5 bg-slate-950/50'
            }`}
          >
<div className="flex items-center gap-3">
              {statusIcon(step.status, step.index)}
              <div>
                <p className={`text-sm font-medium ${
                  step.status === 'done' ? 'text-emerald-200' :
                  step.status === 'running' ? 'text-indigo-200' :
                  step.status === 'error' ? 'text-red-200' :
                  'text-slate-400'
                }`}>
                  {step.label}
                </p>
              </div>
            </div>
            {step.status === 'running' && (
              <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-slate-900">
                <div className="h-full w-full animate-pulse bg-gradient-to-r from-indigo-500 via-sky-400 to-emerald-400" />
              </div>
            )}
          </div>
        ))}
      </div>

      {/* Confirmation gate */}
      {(state.phase === 'shortlist_ready' || state.phase === 'awaiting_confirmation') && (
        <div className="mt-6 space-y-4 rounded-3xl border border-indigo-500/20 bg-indigo-500/5 p-5">
          <p className="text-sm font-semibold text-indigo-200">Confirm post-shortlist actions</p>
          <p className="text-xs leading-6 text-slate-400">
            Once confirmed, the system will schedule interviews, send emails, trigger voice calls, and export the report.
          </p>

          <div className="space-y-3">
            <label className="block text-xs text-slate-400">
              Candidate email(s)
              <input
                type="email"
                value={userEmail}
                onChange={(e) => setUserEmail(e.target.value)}
                placeholder="candidate@example.com"
                className="mt-1 w-full rounded-2xl border border-slate-700 bg-slate-950/70 px-4 py-2.5 text-sm text-white placeholder:text-slate-500 transition focus:border-indigo-400 focus:outline-none focus:ring-2 focus:ring-indigo-500/40"
              />
            </label>
            <label className="block text-xs text-slate-400">
              Candidate phone (for voice call)
              <input
                type="tel"
                value={userPhone}
                onChange={(e) => setUserPhone(e.target.value)}
                placeholder="+1234567890"
                className="mt-1 w-full rounded-2xl border border-slate-700 bg-slate-950/70 px-4 py-2.5 text-sm text-white placeholder:text-slate-500 transition focus:border-indigo-400 focus:outline-none focus:ring-2 focus:ring-indigo-500/40"
              />
            </label>
            <div className="grid grid-cols-2 gap-3">
              <label className="block text-xs text-slate-400">
                Interview date
                <input
                  type="date"
                  value={interviewDate}
                  onChange={(e) => setInterviewDate(e.target.value)}
                  className="mt-1 w-full rounded-2xl border border-slate-700 bg-slate-950/70 px-4 py-2.5 text-sm text-white transition focus:border-indigo-400 focus:outline-none focus:ring-2 focus:ring-indigo-500/40"
                />
              </label>
              <label className="block text-xs text-slate-400">
                Interview time
                <input
                  type="time"
                  value={interviewTime}
                  onChange={(e) => setInterviewTime(e.target.value)}
                  className="mt-1 w-full rounded-2xl border border-slate-700 bg-slate-950/70 px-4 py-2.5 text-sm text-white transition focus:border-indigo-400 focus:outline-none focus:ring-2 focus:ring-indigo-500/40"
                />
              </label>
            </div>
          </div>

          <button
            onClick={handleConfirm}
            className="inline-flex w-full items-center justify-center rounded-3xl bg-indigo-500 px-5 py-3 text-sm font-semibold text-white transition hover:bg-indigo-400"
          >
            Confirm & Execute
          </button>
        </div>
      )}

      {/* Completed state */}
      {state.phase === 'completed' && (
        <div className="mt-6 rounded-3xl border border-emerald-500/20 bg-emerald-500/5 p-5 text-center">
          <svg className="mx-auto h-10 w-10 text-emerald-300" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M9 12.75L11.25 15 15 9.75M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
          </svg>
          <p className="mt-3 text-sm font-semibold text-emerald-200">All actions completed</p>
          <p className="mt-1 text-xs text-slate-400">
            The recruitment pipeline has finished executing all steps.
          </p>
          {state.exportUrl && (
            <a
              href={state.exportUrl}
              download
              className="mt-4 inline-flex items-center gap-2 rounded-3xl bg-emerald-500/10 px-4 py-2 text-xs font-medium text-emerald-200 transition hover:bg-emerald-500/20"
            >
              <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M3 16.5v2.25A2.25 2.25 0 005.25 21h13.5A2.25 2.25 0 0021 18.75V16.5M16.5 12L12 16.5m0 0L7.5 12m4.5 4.5V3" />
              </svg>
              Download Excel Report
            </a>
          )}
        </div>
      )}

      {/* Error state */}
      {state.phase === 'error' && state.error && (
        <div className="mt-6 rounded-3xl border border-red-500/20 bg-red-500/5 p-4 text-center">
          <p className="text-sm text-red-200">{state.error}</p>
          <button
            onClick={onReset}
            className="mt-3 rounded-3xl border border-red-500/20 px-4 py-2 text-xs text-red-300 transition hover:bg-red-500/10"
          >
            Try again
          </button>
        </div>
      )}
    </div>
  );
}
