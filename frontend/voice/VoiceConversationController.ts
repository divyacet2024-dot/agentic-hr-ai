
/**
 * VoiceConversationController.ts
 *
 * Orchestrator that connects the voice I/O layer to the AI Assistant pipeline.
 *
 * Responsibilities:
 * - Subscribe to VoiceManager transcripts.
 * - Drive the VoiceStateMachine (Idle/Listening/Processing/Speaking).
 * - Route every transcript through the assistant's process() for AI responses.
 * - Format the assistant reply via SpeakTextFormatter and speak it.
 * - Continuous voice loop:
 *   user speaks -> AI processes -> AI replies -> microphone listens again.
 * - Uses the authenticated user profile for identity.
 * - Emits the full turn so the UI can drive plan/workflow UI.
 *
 * The controller is generic so it can work with different assistant
 * implementations as long as they satisfy AssistantLike<T>.
 */

import { VoiceManager } from './VoiceManager';
import { VoiceStateMachine, VoiceState } from './VoiceStateMachine';
import { formatForSpeech } from './SpeakTextFormatter';
import { AssistantTurn } from '../conversation/AIAssistant';

/**
 * Text spoken by the assistant.
 */
export type SpeechListener = (text: string) => void;

/**
 * Final transcript received from the microphone.
 */
export type TranscriptListener = (transcript: string) => void;

/**
 * Voice state listener.
 */
export type StateListener = (state: VoiceState) => void;

/**
 * Full AI conversation turn.
 */
export type TurnListener<T extends TurnLike> = (
  turn: T,
  transcript: string
) => void;

/**
 * Minimal shape a turn must expose for the voice pipeline.
 */
export interface TurnLike {
  text: string;
}

/**
 * Minimal assistant abstraction used by the controller.
 */
export interface AssistantLike<T extends TurnLike> {
  process(message: string): T | Promise<T>;
  clearHistory?(): void;
  setUserName?(name: string | null): void;
}

/**
 * Voice controller configuration.
 */
export interface VoiceConversationConfig {
  userName?: string;
  autoGreet?: boolean;
}

/**
 * Main voice conversation controller.
 */
export class VoiceConversationController<
  T extends TurnLike = AssistantTurn
> {
  private voiceManager: VoiceManager;
  private stateMachine: VoiceStateMachine;
  private aiAssistant: AssistantLike<T>;
  private config: VoiceConversationConfig;

  private stateListeners: Set<StateListener> = new Set();
  private assistantSpeechListeners: Set<SpeechListener> = new Set();
  private transcriptListeners: Set<TranscriptListener> = new Set();
  private turnListeners: Set<TurnListener<T>> = new Set();
  private errorListeners: Set<(message: string | null) => void> = new Set();
  private unsubscribeVoiceError: (() => void) | null = null;

  private greeted = false;
  private loopActive = false;
  private isProcessingTranscript = false;
  /** Invalidates completion callbacks from interrupted/replaced TTS turns. */
  private responseToken = 0;

  constructor(
    aiAssistant: AssistantLike<T>,
    voiceManager: VoiceManager,
    config: VoiceConversationConfig = {}
  ) {
    this.aiAssistant = aiAssistant;
    this.voiceManager = voiceManager;

    this.config = {
      userName: '',
      autoGreet: true,
      ...config,
    };

    this.stateMachine = new VoiceStateMachine('idle');

    /**
     * Mirror VoiceStateMachine changes to subscribers.
     */
    this.stateMachine.subscribe((state) => {
      this.stateListeners.forEach((listener) => listener(state));
    });

    /**
     * Route final microphone transcripts through the AI assistant.
     *
     * IMPORTANT:
     * We intentionally do NOT subscribe to onSpeechEnd() here.
     * The controller handles the next listening cycle after speak()
     * resolves inside speakResponse().
     */
    this.voiceManager.onTranscript((transcript) => {
      void this.handleTranscript(transcript);
    });
    this.unsubscribeVoiceError = this.voiceManager.onError((message) => {
      this.notifyError(message);
    });

  }

  /**
   * Returns true if the browser supports speech recognition.
   */
  isSupported(): boolean {
    return this.voiceManager.isSupported();
  }

  /**
   * Current voice state.
   */
  getState(): VoiceState {
    return this.stateMachine.getState();
  }

  /**
   * Set the authenticated user's identity.
   */
  setUserName(name: string | null): void {
    this.config.userName = name || '';

    if (this.aiAssistant.setUserName) {
      this.aiAssistant.setUserName(name);
    }

    console.log(
      '[VoiceController] User name set:',
      this.config.userName
    );
  }

  /**
   * Subscribe to voice state changes.
   */
  onStateChange(listener: StateListener): () => void {
    this.stateListeners.add(listener);

    return () => {
      this.stateListeners.delete(listener);
    };
  }

  onError(listener: (message: string | null) => void): () => void {
    this.errorListeners.add(listener);
    return () => this.errorListeners.delete(listener);
  }

  private notifyError(message: string | null): void {
    this.errorListeners.forEach((listener) => listener(message));
  }

  /**
   * Subscribe to assistant speech.
   * Used to mirror AI responses into the chat UI.
   */
  onAssistantSpeech(listener: SpeechListener): () => void {
    this.assistantSpeechListeners.add(listener);

    return () => {
      this.assistantSpeechListeners.delete(listener);
    };
  }

  /**
   * Subscribe to user transcripts.
   * Used to mirror spoken input into the chat UI.
   */
  onUserTranscript(listener: TranscriptListener): () => void {
    this.transcriptListeners.add(listener);

    return () => {
      this.transcriptListeners.delete(listener);
    };
  }

  /**
   * Subscribe to complete AI turns.
   */
  onTurn(listener: TurnListener<T>): () => void {
    this.turnListeners.add(listener);

    return () => {
      this.turnListeners.delete(listener);
    };
  }

  /**
   * Activate the voice assistant.
   *
   * First activation:
   *   - optionally greets the user
   *   - starts the voice loop after the greeting
   *
   * Subsequent activation:
   *   - starts listening immediately
   */
  activate(): void {
    console.log('[VoiceController] activate()');

    this.notifyError(null);
    this.loopActive = true;

    if (!this.greeted) {
      this.greeted = true;

      if (this.config.autoGreet !== false) {
        this.sendNaturalGreeting();
      } else {
        this.startListening();
      }

      return;
    }

    this.startListening();
  }

  /**
   * Start microphone listening.
   */
  startListening(): void {
    if (!this.loopActive) {
      console.log(
        '[VoiceController] startListening ignored because loop is inactive'
      );
      return;
    }

    console.log('[VoiceController] startListening()');

    this.stateMachine.transition('listening');
    this.voiceManager.startListening();
  }

  /**
   * Stop microphone listening.
   */
  stopListening(): void {
    console.log('[VoiceController] stopListening()');

    this.loopActive = false;
    this.responseToken += 1;
    this.isProcessingTranscript = false;
    this.voiceManager.cancelSpeech();
    this.voiceManager.stopListening();
    this.stateMachine.reset();
  }

  /**
   * Toggle microphone listening.
   */
  toggleListening(): void {
    if (this.getState() === 'speaking' || this.getState() === 'processing') {
      this.interruptAndListen();
      return;
    }

    // Preserve manual microphone use for screens that expose the orb before
    // an explicit greeting/activation action.
    if (!this.loopActive) {
      this.loopActive = true;
    }
    this.voiceManager.toggleListening();
    this.updateStateFromManager();
  }

  /** Stop the current response and hand the microphone back to the user. */
  interruptAndListen(): void {
    this.notifyError(null);
    this.loopActive = true;
    this.responseToken += 1;
    this.isProcessingTranscript = false;
    this.voiceManager.cancelSpeech();
    this.voiceManager.stopListening();
    this.startListening();
  }

  /**
   * Send a natural greeting through the AI assistant.
   */
  sendNaturalGreeting(): void {
    const name = this.config.userName;

    const greetingPrompt = name
      ? `Hello, greet me as ${name}. Keep it brief and natural.`
      : 'Greet me naturally and briefly as RecruitAI.';

    this.stateMachine.transition('processing');

    const requestToken = ++this.responseToken;
    (async () => {
      try {
        const turn = await this.aiAssistant.process(greetingPrompt);
        if (!this.loopActive || requestToken !== this.responseToken) return;

        this.turnListeners.forEach((listener) => {
          listener(turn, '');
        });

        this.speakResponse(turn.text);
      } catch (error) {
        console.error(
          '[VoiceController] Greeting error:',
          error
        );
        if (!this.loopActive || requestToken !== this.responseToken) return;
        this.notifyError(error instanceof Error ? error.message : 'The voice assistant could not generate a reply.');

        if (this.loopActive) {
          this.startListening();
        }
      }
    })();
  }

  /**
   * Handle a final transcript from the microphone.
   *
   * Flow:
   * microphone
   * -> transcript
   * -> AI assistant
   * -> AI response
   * -> speech
   * -> microphone again
   */
  private async handleTranscript(
    transcript: string
  ): Promise<void> {
    const cleanedTranscript = transcript.trim();

    if (!cleanedTranscript || !this.loopActive) {
      return;
    }

    this.notifyError(null);

    if (this.isProcessingTranscript) {
      console.warn('[VoiceController] Ignoring transcript while another turn is processing.');
      return;
    }

    this.isProcessingTranscript = true;

    // A completed final result owns this turn. Stop recognition before the
    // asynchronous assistant call so continuous recognition cannot produce a
    // second transcript for the same interaction.
    const requestToken = ++this.responseToken;
    this.voiceManager.cancelSpeech();
    this.voiceManager.stopListening();

    console.log(
      '[VoiceController] handleTranscript:',
      cleanedTranscript
    );

    /**
     * Mirror user speech into the chat UI.
     */
    this.transcriptListeners.forEach((listener) => {
      listener(cleanedTranscript);
    });

    /**
     * Move controller into processing state.
     */
    this.stateMachine.transition('processing');

    try {
      /**
       * Send transcript through the AI assistant.
       */
      const turn = await this.aiAssistant.process(
        cleanedTranscript
      );
      if (!this.loopActive || requestToken !== this.responseToken) return;

      /**
       * Emit complete AI turn to the UI.
       */
      this.turnListeners.forEach((listener) => {
        listener(turn, cleanedTranscript);
      });

      /**
       * Speak AI response.
       */
      this.isProcessingTranscript = false;
      this.speakResponse(turn.text);
    } catch (error) {
      console.error(
        '[VoiceController] AI processing error:',
        error
      );
      if (!this.loopActive || requestToken !== this.responseToken) return;
      this.notifyError(error instanceof Error ? error.message : 'The voice assistant could not process that request.');

      this.stateMachine.transition('idle');
      this.isProcessingTranscript = false;

      /**
       * If the voice loop is still active, allow the user
       * to try again.
       */
      if (this.loopActive) {
        this.startListening();
      }
    }
  }

  /**
   * Speak an assistant response.
   *
   * The important part of the loop is here:
   *
   * AI response
   * -> speak()
   * -> Promise resolves
   * -> startListening()
   *
   * We intentionally do NOT use VoiceManager.onSpeechEnd()
   * for this controller loop.
   */
  private speakResponse(text: string): void {
    const speechText = formatForSpeech(text);
    const responseToken = ++this.responseToken;

    if (!speechText.trim()) {
      if (this.loopActive) {
        this.startListening();
      }

      return;
    }

    /**
     * Mirror AI response into chat.
     */
    this.assistantSpeechListeners.forEach((listener) => {
      listener(text);
    });

    /**
     * AI is speaking.
     */
    this.stateMachine.transition('speaking');

    // Browser SpeechRecognition cannot reliably distinguish speaker output
    // from the recruiter's voice. Prioritize reliable turn-taking: keep the
    // microphone intentionally stopped until this TTS turn has completed.
    this.voiceManager.stopListening();

    /**
     * Speak the response.
     *
     * Once the complete speech promise resolves,
     * automatically start listening again.
     */
    void this.voiceManager
      .speak(speechText)
      .then(() => {
        if (!this.loopActive || responseToken !== this.responseToken) {
          return;
        }

        console.log(
          '[VoiceController] AI finished speaking -> starting microphone'
        );

        this.startListening();
      })
      .catch((error) => {
        console.error(
          '[VoiceController] Speech error:',
          error
        );
        if (responseToken !== this.responseToken) return;
        this.notifyError(error instanceof Error ? error.message : 'Speech playback failed. Please try again.');

        if (this.loopActive && responseToken === this.responseToken) {
          this.startListening();
        }
      });
  }

  /**
   * Reconcile controller state with VoiceManager state.
   */
  private updateStateFromManager(): void {
    const actual = this.voiceManager.getState();

    if (actual === 'listening') {
      this.stateMachine.transition('listening');
    } else if (actual === 'speaking') {
      this.stateMachine.transition('speaking');
    } else if (actual === 'idle') {
      this.stateMachine.transition('idle');
    }
  }

  /**
   * Reset the voice assistant and conversation.
   */
  reset(): void {
    console.log('[VoiceController] reset()');

    this.loopActive = false;
    this.responseToken += 1;
    this.isProcessingTranscript = false;

    this.voiceManager.cancelSpeech();
    this.voiceManager.stopListening();

    this.stateMachine.reset();

    this.aiAssistant.clearHistory?.();

    this.greeted = false;
  }

  /**
   * Clean up resources.
   */
  destroy(): void {
    console.log('[VoiceController] destroy()');

    this.loopActive = false;
    this.responseToken += 1;
    this.isProcessingTranscript = false;

    this.voiceManager.destroy();
    this.unsubscribeVoiceError?.();
    this.unsubscribeVoiceError = null;

    this.stateListeners.clear();
    this.assistantSpeechListeners.clear();
    this.transcriptListeners.clear();
    this.turnListeners.clear();
  }
}
