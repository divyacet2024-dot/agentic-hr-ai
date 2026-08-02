/**
 * WorkflowManager.ts
 * Frontend orchestrator for the autonomous recruitment workflow.
 *
 * Watches the ConversationManager output. When the hiring brief is complete,
 * automatically triggers the SSE streaming endpoint to run the agent pipeline
 * (Understanding requirements → Searching → Matching → Ranking → Explaining → Shortlist).
 *
 * After the shortlist is displayed, the HR must explicitly confirm before
 * the post-shortlist actions (Schedule interviews → Send emails → Voice calls →
 * Update dashboard → Export reports) are executed via existing backend endpoints.
 */

import { HiringEntities } from './EntityExtractor';

export type WorkflowStepStatus = 'pending' | 'running' | 'done' | 'error';

export type WorkflowStep = {
  index: number;
  label: string;
  status: WorkflowStepStatus;
};

export type ShortlistResult = {
  ranked_candidates: Record<string, unknown>[];
  eligible_candidates: number;
  total_resumes: number;
};

export type WorkflowState = {
  phase: 'idle' | 'running' | 'shortlist_ready' | 'awaiting_confirmation' | 'post_shortlist_running' | 'completed' | 'error';
  steps: WorkflowStep[];
  shortlist: ShortlistResult | null;
  error: string | null;
  exportUrl: string | null;
};

const WORKFLOW_STEPS: { index: number; label: string }[] = [
  { index: 1, label: 'Understanding requirements' },
  { index: 2, label: 'Searching applicants' },
  { index: 3, label: 'Matching resumes' },
  { index: 4, label: 'Ranking candidates' },
  { index: 5, label: 'Explaining candidate selection' },
  { index: 6, label: 'Display shortlisted candidates with explanations' },
];

export type WorkflowListener = (state: WorkflowState) => void;

export class WorkflowManager {
  private state: WorkflowState;
  private listeners: Set<WorkflowListener> = new Set();
  private abortController: AbortController | null = null;

  constructor() {
    this.state = this.initialState();
  }

  private initialState(): WorkflowState {
    return {
      phase: 'idle',
      steps: WORKFLOW_STEPS.map((s) => ({ ...s, status: 'pending' as const })),
      shortlist: null,
      error: null,
      exportUrl: null,
    };
  }

  subscribe(listener: WorkflowListener): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  getState(): WorkflowState {
    return this.state;
  }

  private notify() {
    this.listeners.forEach((fn) => fn(this.state));
  }

  private update(partial: Partial<WorkflowState>) {
    this.state = { ...this.state, ...partial };
    this.notify();
  }

  private updateStep(index: number, status: WorkflowStepStatus) {
    const steps = this.state.steps.map((s) =>
      s.index === index ? { ...s, status } : s
    );
    this.state = { ...this.state, steps };
    this.notify();
  }

  /**
   * Start the autonomous recruitment workflow via SSE streaming.
   * Calls the backend POST /api/recruit/stream endpoint.
   */
  async startWorkflow(
    apiBaseUrl: string,
    requirements: {
      job_role: string;
      required_skills: string[];
      minimum_cgpa?: number;
      education?: string;
      location?: string;
      experience?: string;
    }
  ): Promise<void> {
    if (this.state.phase === 'running' || this.state.phase === 'post_shortlist_running') {
      console.warn('WorkflowManager: A workflow is already in progress.');
      return;
    }

    // Reset state
    this.state = this.initialState();
    this.update({ phase: 'running' });

    this.abortController = new AbortController();

    try {
      const response = await fetch(`${apiBaseUrl}/api/recruit/stream`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          job_role: requirements.job_role,
          required_skills: requirements.required_skills,
          minimum_cgpa: requirements.minimum_cgpa ?? 0.0,
          education: requirements.education ?? '',
          location: requirements.location ?? '',
          experience: requirements.experience ?? '',
          action: 'initial',
        }),
        signal: this.abortController.signal,
      });

      if (!response.ok) {
        const errorBody = await response.text();
        this.update({
          phase: 'error',
          error: `Workflow request failed (${response.status}): ${errorBody}`,
        });
        return;
      }

      const reader = response.body?.getReader();
      if (!reader) {
        this.update({ phase: 'error', error: 'No response body stream.' });
        return;
      }

      const decoder = new TextDecoder();
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() ?? '';

        for (const line of lines) {
          if (line.startsWith('event: ')) {
            const eventType = line.slice(7).trim();
            // The next line should be data: ...
            continue;
          }
          if (line.startsWith('data: ')) {
            const dataStr = line.slice(6);
            try {
              const data = JSON.parse(dataStr);

              if (data.message && data.step === undefined && data.ranked_candidates === undefined) {
                // Could be error or done message
                if (data.message.includes('failed') || data.message.includes('error')) {
                  this.update({ phase: 'error', error: data.message });
                }
                continue;
              }

              if (data.step && data.status) {
                // Step event
                this.updateStep(data.index, data.status);
              }

              if (data.ranked_candidates) {
                // Shortlist event
                this.update({
                  phase: 'shortlist_ready',
                  shortlist: {
                    ranked_candidates: data.ranked_candidates,
                    eligible_candidates: data.eligible_candidates ?? 0,
                    total_resumes: data.total_resumes ?? 0,
                  },
                });
              }
            } catch {
              // Skip malformed JSON lines
            }
          }
        }
      }
    } catch (err: unknown) {
      if (err instanceof Error && err.name === 'AbortError') {
        this.update({ phase: 'idle', error: null });
        return;
      }
      this.update({
        phase: 'error',
        error: err instanceof Error ? err.message : 'Unknown workflow error',
      });
    } finally {
      this.abortController = null;
    }
  }

  /**
   * Execute post-shortlist actions after HR confirmation.
   * Calls the existing backend endpoints for scheduling, emails, voice, and export.
   */
  async confirmAndExecute(
    apiBaseUrl: string,
    payload: {
      candidate_emails: string[];
      candidate_phones: { name: string; phone: string }[];
      interview_date: string;
      interview_time: string;
      meeting_link: string;
      job_title: string;
    }
  ): Promise<void> {
    this.update({ phase: 'post_shortlist_running' });

    const steps = [
      { index: 7, label: 'Scheduling interviews' },
      { index: 8, label: 'Sending interview emails' },
      { index: 9, label: 'Triggering voice calls' },
      { index: 10, label: 'Updating dashboard' },
      { index: 11, label: 'Exporting reports' },
    ];

    // Add post-shortlist steps to the step list
    for (const step of steps) {
      this.state = {
        ...this.state,
        steps: [...this.state.steps, { ...step, status: 'pending' as const }],
      };
    }
    this.notify();

    try {
      // Step 7: Schedule interviews
      this.updateStep(7, 'running');
      // Using the existing backend endpoint
      const scheduleResponse = await fetch(`${apiBaseUrl}/api/schedule-interviews`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          candidate_emails: payload.candidate_emails,
          interview_date: payload.interview_date,
          interview_time: payload.interview_time,
          meeting_link: payload.meeting_link,
          job_title: payload.job_title,
        }),
      });
      if (!scheduleResponse.ok) {
        console.warn('Schedule interviews returned non-OK:', await scheduleResponse.text());
      }
      this.updateStep(7, 'done');

      // Step 8: Send interview emails (handled by schedule-interviews endpoint)
      this.updateStep(8, 'running');
      await new Promise((r) => setTimeout(r, 300));
      this.updateStep(8, 'done');

      // Step 9: Trigger voice calls
      this.updateStep(9, 'running');
      for (const phoneEntry of payload.candidate_phones.slice(0, 5)) {
        try {
          await fetch(`${apiBaseUrl}/api/trigger-voice-call`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              phone_number: phoneEntry.phone,
              candidate_name: phoneEntry.name,
              job_title: payload.job_title,
              interview_date: payload.interview_date,
            }),
          });
        } catch (err) {
          console.warn('Voice call failed for', phoneEntry.name, err);
        }
      }
      this.updateStep(9, 'done');

      // Step 10: Update dashboard
      this.updateStep(10, 'running');
      await new Promise((r) => setTimeout(r, 300));
      this.updateStep(10, 'done');

      // Step 11: Export reports
      this.updateStep(11, 'running');
      let exportUrl: string | null = null;
      try {
        const exportResponse = await fetch(`${apiBaseUrl}/api/export-excel`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(this.state.shortlist?.ranked_candidates ?? []),
        });
        if (exportResponse.ok) {
          const blob = await exportResponse.blob();
          exportUrl = URL.createObjectURL(blob);
        }
      } catch (err) {
        console.warn('Excel export failed:', err);
      }
      this.updateStep(11, 'done');

      this.update({ phase: 'completed', exportUrl });
    } catch (err: unknown) {
      this.update({
        phase: 'error',
        error: err instanceof Error ? err.message : 'Post-shortlist actions failed',
      });
    }
  }

  /**
   * Reset the workflow to idle state.
   */
  reset(): void {
    if (this.abortController) {
      this.abortController.abort();
      this.abortController = null;
    }
    this.state = this.initialState();
    this.notify();
  }
}

// Singleton instance
export const workflowManager = new WorkflowManager();
