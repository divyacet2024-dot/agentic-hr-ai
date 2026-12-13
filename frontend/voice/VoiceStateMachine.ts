/**
 * VoiceStateMachine.ts
 * A tiny, testable finite state machine for the microphone / voice states.
 *
 * States (exactly as required by Phase 5):
 *   Idle       -> not listening, not speaking, not processing.
 *   Listening  -> microphone is capturing speech.
 *   Processing -> a transcript is being routed through the conversation pipeline.
 *   Speaking   -> the AI is speaking a response (TTS).
 *
 * Transitions are guarded so the UI can never enter an invalid state. The
 * machine also exposes an `interrupt` transition to support barge-in (the
 * recruiter speaking while the AI is speaking).
 *
 * Single responsibility (SOLID): this class ONLY owns state transitions.
 * It has no knowledge of speech recognition, synthesis, or conversation logic.
 */

export type VoiceState = 'idle' | 'listening' | 'processing' | 'speaking';

export type VoiceStateListener = (state: VoiceState) => void;

/**
 * Valid transitions between voice states.
 * Each key maps to the set of states it may transition FROM.
 */
const VALID_TRANSITIONS: Record<VoiceState, VoiceState[]> = {
  idle: ['listening', 'processing', 'speaking'],
  listening: ['idle', 'processing'],
  processing: ['idle', 'speaking', 'listening'],
  speaking: ['idle', 'processing', 'listening'],
};

export class VoiceStateMachine {
  private state: VoiceState;
  private listeners: Set<VoiceStateListener> = new Set();

  constructor(initialState: VoiceState = 'idle') {
    this.state = initialState;
  }

  /**
   * Request a transition to the given state. Invalid transitions are ignored.
   * @param next - The target state.
   * @returns True if the transition was applied, false if it was invalid.
   */
  transition(next: VoiceState): boolean {
    if (next === this.state) {
      return true;
    }
    const allowed = VALID_TRANSITIONS[next];
    if (!allowed || !allowed.includes(this.state)) {
      return false;
    }
    this.state = next;
    this.notify();
    return true;
  }

  /**
   * Barge-in: allow the recruiter to interrupt AI speech and move straight
   * to listening (or processing). This is intentionally permissive so the
   * user can always take control.
   */
  interrupt(next: VoiceState = 'listening'): boolean {
    this.state = next;
    this.notify();
    return true;
  }

  /**
   * Reset to the idle state.
   */
  reset(): void {
    this.state = 'idle';
    this.notify();
  }

  /**
   * Get the current state.
   */
  getState(): VoiceState {
    return this.state;
  }

  /**
   * Subscribe to state changes. Returns an unsubscribe function.
   */
  subscribe(listener: VoiceStateListener): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  private notify(): void {
    this.listeners.forEach((listener) => listener(this.state));
  }
}
