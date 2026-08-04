/**
 * useWorkflowSSE.ts
 * 
 * Custom React hook for handling SSE connections to the recruitment workflow.
 * Provides auto-reconnection on disconnect and proper management of paused state
 * for HR confirmation.
 * 
 * Usage:
 *   const { state, confirmShortlist, reconnect } = useWorkflowSSE(sessionId);
 */

import { useEffect, useRef, useState, useCallback } from 'react';

export type WorkflowStatus = 'idle' | 'streaming' | 'paused' | 'done' | 'error';

export interface WorkflowState {
  status: WorkflowStatus;
  data: any;
  error: string | null;
  lastEvent: string | null;
}

export function useWorkflowSSE(sessionId?: string) {
  const [state, setState] = useState<WorkflowState>({
    status: 'idle',
    data: null,
    error: null,
    lastEvent: null,
  });
  
  const eventSourceRef = useRef<EventSource | null>(null);
  const reconnectAttempts = useRef(0);
  const maxReconnectAttempts = 5;
  const isManualClose = useRef(false);

  const close = useCallback(() => {
    isManualClose.current = true;
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      eventSourceRef.current = null;
    }
  }, []);

  const connect = useCallback(() => {
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
    }

    isManualClose.current = false;

    // Build URL with session ID if provided
    const url = sessionId 
      ? `/api/recruit/stream?session=${encodeURIComponent(sessionId)}`
      : '/api/recruit/stream';

    const es = new EventSource(url);
    eventSourceRef.current = es;

    // Handle regular messages
    es.onmessage = (event) => {
      try {
        const parsed = JSON.parse(event.data);
        setState((prev) => ({ ...prev, data: parsed }));
        
        // Check for shortlist ready - pause for HR confirmation
        if (parsed.type === 'shortlist_ready' || parsed.event === 'shortlisted_candidates_ready') {
          setState((prev) => ({ ...prev, status: 'paused' }));
        }
        
        // Check for completion
        if (parsed.type === 'complete' || parsed.event === 'done') {
          setState((prev) => ({ ...prev, status: 'done' }));
          close();
        }
        
        // Check for errors
        if (parsed.type === 'error' || parsed.event === 'error') {
          setState((prev) => ({ ...prev, status: 'error', error: parsed.message || 'Unknown error' }));
        }

        reconnectAttempts.current = 0;
      } catch (e) {
        console.error('SSE Parse error:', e);
      }
    };

    // Handle step events
    es.addEventListener('step', (e: MessageEvent) => {
      try {
        const parsed = JSON.parse(e.data);
        setState((prev) => ({ ...prev, data: parsed, lastEvent: 'step' }));
      } catch (e) {
        console.error('Step event parse error:', e);
      }
    });

    // Handle workflow progress events (Phase 3)
    const workflowEvents = [
      'understanding_requirements',
      'searching_applicants',
      'matching_resumes',
      'ranking_candidates',
      'explaining_candidate_selection',
      'shortlisted_candidates_ready',
      'waiting_for_hr_confirmation',
      'scheduling_interviews',
      'sending_emails',
      'triggering_voice_calls',
      'updating_dashboard',
      'exporting_reports',
    ];

    workflowEvents.forEach((eventType) => {
      es.addEventListener(eventType, (e: MessageEvent) => {
        try {
          const parsed = JSON.parse(e.data);
          setState((prev) => ({ 
            ...prev, 
            data: { ...prev.data, [eventType]: parsed },
            lastEvent: eventType 
          }));

          // Pause when waiting for HR confirmation
          if (eventType === 'waiting_for_hr_confirmation') {
            setState((prev) => ({ ...prev, status: 'paused' }));
          }
        } catch (e) {
          console.error(`${eventType} event parse error:`, e);
        }
      });
    });

    // Auto-Reconnect logic to fix "stopped in middle" issue
    es.onerror = () => {
      console.warn('SSE connection error, attempting reconnect...');
      close();
      
      if (!isManualClose.current && reconnectAttempts.current < maxReconnectAttempts) {
        const timeout = Math.min(1000 * (2 ** reconnectAttempts.current), 10000);
        reconnectAttempts.current += 1;
        
        setState((prev) => ({ 
          ...prev, 
          status: 'streaming',
          error: null 
        }));
        
        setTimeout(() => {
          if (!isManualClose.current) {
            connect();
          }
        }, timeout);
      } else if (reconnectAttempts.current >= maxReconnectAttempts) {
        setState((prev) => ({ 
          ...prev, 
          status: 'error',
          error: `Connection failed after ${maxReconnectAttempts} attempts` 
        }));
      }
    };

    setState((prev) => ({ ...prev, status: 'streaming', error: null }));

    return () => {
      close();
    };
  }, [sessionId, close]);

  /**
   * Confirm shortlist and proceed with post-shortlist actions.
   * Sends a POST request to the backend to continue the workflow.
   */
  const confirmShortlist = useCallback(async (payload: {
    candidateIds?: string[];
    candidate_emails?: string[];
    candidate_phones?: { name: string; phone: string }[];
    interview_date?: string;
    interview_time?: string;
    meeting_link?: string;
    job_title?: string;
  }) => {
    try {
      const response = await fetch('/api/recruit/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...payload,
          action: 'confirm',
          session: sessionId,
        }),
      });

      if (!response.ok) {
        throw new Error('Failed to confirm shortlist');
      }

      setState((prev) => ({ ...prev, status: 'streaming' }));
      
      // Reconnect to get post-shortlist updates
      reconnectAttempts.current = 0;
      connect();
    } catch (error) {
      setState((prev) => ({ 
        ...prev, 
        status: 'error',
        error: error instanceof Error ? error.message : 'Failed to confirm shortlist'
      }));
    }
  }, [sessionId, connect]);

  /**
   * Manually trigger reconnection.
   */
  const reconnect = useCallback(() => {
    reconnectAttempts.current = 0;
    connect();
  }, [connect]);

  // Auto-connect on mount or when sessionId changes
  useEffect(() => {
    if (sessionId !== undefined) {
      connect();
    }
    return () => {
      close();
    };
  }, [sessionId, connect, close]);

  return { 
    state, 
    confirmShortlist, 
    reconnect,
    close 
  };
}