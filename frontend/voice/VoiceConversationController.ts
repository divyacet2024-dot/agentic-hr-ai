/**
 * VoiceConversationController.ts
 * Orchestrator that connects the voice I/O layer to the EXISTING conversation
 * pipeline. This is the ONLY place where voice is bridged to conversation.
 *
 * Responsibilities:
 *  - Subscribe to VoiceManager transcripts.
 *  - Drive the VoiceStateMachine (Idle/Listening/Processing/Speaking).
 *  - Route every transcript through the SAME ConversationManager.process()
 *    call that text input uses (shared conversation state between voice and
 *    text — no duplicate business logic).
 *  - Format the assistant reply via SpeakTextFormatter and speak it.
 *  - Auto-greeting on first activation, reusing ResponseGenerator output.
 *  - Emit the full turn so the UI layer can drive plan/workflow UI using the
 *    same helpers it already uses for typed input (no duplicated logic here).
 *
 * SOLID: depends on the stable ConversationManager abstraction (DIP), owns
 * orchestration only (single responsibility), and holds no business logic.
 */

import { VoiceManager } from './VoiceManager';
import { VoiceStateMachine, VoiceState } from './VoiceStateMachine';
import { formatForSpeech } from './SpeakTextFormatter';
import { ConversationManager, ManagerTurn } from '../conversation/ConversationManager';

export type SpeechListener = (text: string) => void;
export type TranscriptListener = (transcript: string) => void;
export type StateListener = (state: VoiceState) => void;
export type TurnListener = (turn: ManagerTurn, transcript: string) => void;

export interface VoiceConversationConfig {
  userName?: string;
  autoGreet?: boolean;
}

export class VoiceConversationController {
  private voiceManager: VoiceManager;
  private stateMachine: VoiceStateMachine;
  private conversationManager: ConversationManager;
  private config: VoiceConversationConfig;

  private stateListeners: Set<StateListener> = new Set();
  private assistantSpeechListeners: Set<SpeechListener> = new Set();
  private transcriptListeners: Set<TranscriptListener> = new Set();
  private turnListeners: Set<TurnListener> = new Set();

  private greeted = false;

  constructor(
    conversationManager: ConversationManager,
    voiceManager: VoiceManager,
    config: VoiceConversationConfig = {}
  ) {
    this.conversationManager = conversationManager;
    this.voiceManager = voiceManager;
    this.config = {
      userName: 'Priya',
      autoGreet: true,
      ...config,
    };
    this.stateMachine = new VoiceStateMachine('idle');

    // Mirror state machine changes to subscribers.
    this.stateMachine.subscribe((state) => {
      this.stateListeners.forEach((listener) => listener(state));
    });

    // Route final transcripts through the SAME pipeline as text.
    this.voiceManager.onTranscript((transcript) => {
      this.handleTranscript(transcript);
    });
  }

  /** Returns true if the browser supports speech recognition. */
  isSupported(): boolean {
    return this.voiceManager.isSupported();
  }

  /** Current voice state. */
  getState(): VoiceState {
    return this.stateMachine.getState();
  }

  /**
   * Subscribe to voice state changes.
   */
  onStateChange(listener: StateListener): () => void {
    this.stateListeners.add(listener);
    return () => this.stateListeners.delete(listener);
  }

  /**
   * Subscribe to the assistant's spoken text (to mirror into chat).
   */
  onAssistantSpeech(listener: SpeechListener): () => void {
    this.assistantSpeechListeners.add(listener);
    return () => this.assistantSpeechListeners.delete(listener);
  }

  /**
   * Subscribe to the user's spoken transcripts (to mirror into chat).
   */
  onUserTranscript(listener: TranscriptListener): () => void {
    this.transcriptListeners.add(listener);
    return () => this.transcriptListeners.delete(listener);
  }

  /**
   * Subscribe to the full turn result after the conversation pipeline runs.
   * The UI uses this to drive plan/workflow state with its own helpers.
   */
  onTurn(listener: TurnListener): () => void {
    this.turnListeners.add(listener);
    return () => this.turnListeners.delete(listener);
  }

  /**
   * Activate the voice assistant: auto-greet (if enabled) and start listening.
   */
  activate(): void {
    if (this.config.autoGreet && !this.greeted) {
      this.greeted = true;
      this.sendGreeting();
    } else {
      this.startListening();
    }
  }

  /**
   * Start listening.
   */
  startListening(): void {
    this.stateMachine.transition('listening');
    this.voiceManager.startListening();
  }

  /**
   * Stop listening.
   */
  stopListening(): void {
    this.voiceManager.stopListening();
    this.stateMachine.transition('idle');
  }

  /**
   * Toggle listening.
   */
  toggleListening(): void {
    this.voiceManager.toggleListening();
    this.updateStateFromManager();
  }

  /**
   * Send the auto-greeting through the existing ResponseGenerator pipeline.
   * The greeting copy originates from the conversation pipeline, not here.
   */
  sendGreeting(): void {
    // Route a greeting through the SAME pipeline so ResponseGenerator owns
    // the copy. Handler: "Hello Priya 👋 / I am RecruitAI. / How can I help you today?"
    const turn = this.conversationManager.process('Hello');
    this.turnListeners.forEach((listener) => listener(turn, ''));
    this.speakResponse(turn.text);
    // After greeting, begin listening for the HR's reply.
    setTimeout(() => this.startListening(), 1200);
  }

  /**
   * Handle a final transcript from the microphone.
   * This is the exact same path as a typed message: manager.process(transcript).
   */
  private handleTranscript(transcript: string): void {
    // Notify the transcript listeners (chat mirror).
    this.transcriptListeners.forEach((listener) => listener(transcript));

    this.stateMachine.transition('processing');

    // Run the EXACT same conversation pipeline as the text input box.
    const turn = this.conversationManager.process(transcript);

    // Emit the turn so the UI drives plan/workflow with its existing helpers.
    this.turnListeners.forEach((listener) => listener(turn, transcript));

    // Speak the assistant's reply (generated by ResponseGenerator).
    this.speakResponse(turn.text);
  }

  /**
   * Speak a response (formatted for speech) and mirror it to listeners.
   */
  private speakResponse(text: string): void {
    const speechText = formatForSpeech(text);
    this.assistantSpeechListeners.forEach((listener) => listener(text));
    this.stateMachine.transition('speaking');
    this.voiceManager.speak(speechText);
  }

  /**
   * Reconcile our state machine with the actual VoiceManager state
   * (e.g., after a toggle where the browser may restart listening).
   */
  private updateStateFromManager(): void {
    const actual = this.voiceManager.getState();
    if (actual === 'listening') {
      this.stateMachine.transition('listening');
    } else if (actual === 'idle') {
      this.stateMachine.transition('idle');
    }
  }

  /**
   * Reset the voice assistant and conversation.
   */
  reset(): void {
    this.voiceManager.cancelSpeech();
    this.voiceManager.stopListening();
    this.stateMachine.reset();
    this.conversationManager.reset();
    this.greeted = false;
  }

  /**
   * Clean up resources.
   */
  destroy(): void {
    this.voiceManager.destroy();
    this.stateListeners.clear();
    this.assistantSpeechListeners.clear();
    this.transcriptListeners.clear();
    this.turnListeners.clear();
  }
}
