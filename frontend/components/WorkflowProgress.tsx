'use client';

import { useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import { Check, Loader2, X, RotateCcw, Download, CheckCircle2 } from 'lucide-react';
import { workflowManager, WorkflowStep, WorkflowState, WorkflowStepStatus } from '../conversation/WorkflowManager';
import GlassCard from './common/GlassCard';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { cn } from '@/lib/utils';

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
          <span className="grid h-8 w-8 place-items-center rounded-full bg-emerald-500/20 text-emerald-300">
            <Check className="h-4 w-4" />
          </span>
        );
      case 'running':
        return (
          <span className="grid h-8 w-8 place-items-center rounded-full bg-primary/20 text-primary-300">
            <Loader2 className="h-4 w-4 animate-spin" />
          </span>
        );
      case 'error':
        return (
          <span className="grid h-8 w-8 place-items-center rounded-full bg-red-500/20 text-red-300">
            <X className="h-4 w-4" />
          </span>
        );
      default:
        return (
          <span className="grid h-8 w-8 place-items-center rounded-full bg-slate-800 text-slate-500">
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
      case 'idle': return 'Workflow will start automatically when the hiring brief is complete.';
      case 'running': return 'Running autonomous recruitment workflow...';
      case 'shortlist_ready': return `Shortlist ready — ${state.shortlist?.eligible_candidates ?? 0} eligible candidates found. Review and confirm below.`;
      case 'awaiting_confirmation': return `Workflow paused — ${state.shortlist?.eligible_candidates ?? 0} candidates shortlisted. Awaiting HR confirmation to proceed.`;
      case 'post_shortlist_running': return 'Executing post-shortlist actions...';
      case 'completed': return 'Workflow completed successfully.';
      case 'error': return `Error: ${state.error}`;
    }
  };

  return (
    <GlassCard className="p-6">
      <div className="mb-4 flex items-center justify-between gap-4">
        <div>
          <p className="text-sm uppercase tracking-[0.2em] text-primary-300/80">Workflow progress</p>
          <h3 className="mt-2 text-xl font-semibold text-white">Agentic pipeline</h3>
        </div>
        {state.phase !== 'idle' && (
          <Button variant="ghost" size="sm" onClick={onReset} className="gap-1.5 text-slate-400 hover:text-red-300">
            <RotateCcw className="h-4 w-4" /> Reset
          </Button>
        )}
      </div>

      <p className="mb-5 text-sm leading-6 text-slate-400">{phaseLabel()}</p>

      {/* Step list */}
      <div className="space-y-3">
        {state.steps.map((step) => (
          <motion.div
            key={step.index}
            initial={{ opacity: 0, x: -8 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ delay: 0.03 * step.index, duration: 0.3 }}
            className={cn(
              'rounded-2xl border p-4 transition-colors',
              step.status === 'done' && 'border-emerald-500/20 bg-emerald-500/5',
              step.status === 'running' && 'border-primary/30 bg-primary/10',
step.status === 'error' && 'border-red-500/20 bg-red-500/5',
              step.status === 'pending' && 'border-white/5 bg-slate-950/40'
            )}
          >
            <div className="flex items-center gap-3">
              {statusIcon(step.status, step.index)}
              <p className={cn(
                'text-sm font-medium',
                step.status === 'done' ? 'text-emerald-200' :
                step.status === 'running' ? 'text-primary-200' :
                step.status === 'error' ? 'text-red-200' : 'text-slate-400'
              )}>
                {step.label}
              </p>
            </div>
            {step.status === 'running' && (
              <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-slate-900">
                <div className="h-full w-full animate-pulse bg-gradient-to-r from-primary via-accent to-emerald-400" />
              </div>
            )}
          </motion.div>
        ))}
      </div>

      {/* Confirmation gate */}
      {(state.phase === 'shortlist_ready' || state.phase === 'awaiting_confirmation') && (
        <div className="mt-6 space-y-4 rounded-2xl border border-primary/20 bg-primary/5 p-5">
          <p className="text-sm font-semibold text-primary-200">Confirm post-shortlist actions</p>
          <p className="text-xs leading-6 text-slate-400">
            Once confirmed, the system will schedule interviews, send emails, trigger voice calls, and export the report.
          </p>

          <div className="space-y-3">
            <label className="block text-xs text-slate-400">
              Candidate email(s)
              <Input
                type="email"
                value={userEmail}
                onChange={(e) => setUserEmail(e.target.value)}
                placeholder="candidate@example.com"
                className="mt-1"
              />
            </label>
            <label className="block text-xs text-slate-400">
              Candidate phone (for voice call)
              <Input
                type="tel"
                value={userPhone}
                onChange={(e) => setUserPhone(e.target.value)}
                placeholder="+1234567890"
                className="mt-1"
              />
            </label>
            <div className="grid grid-cols-2 gap-3">
              <label className="block text-xs text-slate-400">
                Interview date
                <Input
                  type="date"
                  value={interviewDate}
                  onChange={(e) => setInterviewDate(e.target.value)}
                  className="mt-1"
                />
              </label>
              <label className="block text-xs text-slate-400">
                Interview time
                <Input
                  type="time"
                  value={interviewTime}
                  onChange={(e) => setInterviewTime(e.target.value)}
                  className="mt-1"
                />
              </label>
            </div>
          </div>

          <Button onClick={handleConfirm} variant="glow" className="w-full">
            Confirm & Execute
          </Button>
        </div>
      )}

      {/* Completed state */}
      {state.phase === 'completed' && (
        <div className="mt-6 rounded-2xl border border-emerald-500/20 bg-emerald-500/5 p-5 text-center">
          <CheckCircle2 className="mx-auto h-10 w-10 text-emerald-300" />
          <p className="mt-3 text-sm font-semibold text-emerald-200">All actions completed</p>
          <p className="mt-1 text-xs text-slate-400">The recruitment pipeline has finished executing all steps.</p>
          {state.exportUrl && (
            <a
              href={state.exportUrl}
              download
              className="mt-4 inline-flex items-center gap-2 rounded-xl bg-emerald-500/10 px-4 py-2 text-xs font-medium text-emerald-200 transition hover:bg-emerald-500/20"
            >
              <Download className="h-4 w-4" /> Download Excel Report
            </a>
          )}
        </div>
      )}

      {/* Error state */}
      {state.phase === 'error' && state.error && (
        <div className="mt-6 rounded-2xl border border-red-500/20 bg-red-500/5 p-4 text-center">
          <p className="text-sm text-red-200">{state.error}</p>
          <Button variant="destructive" size="sm" onClick={onReset} className="mt-3">
            Try again
          </Button>
        </div>
      )}
    </GlassCard>
  );
}
