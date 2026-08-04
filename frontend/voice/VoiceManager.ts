/**
 * VoiceManager.ts
 * A pure I/O adapter for the browser Speech APIs.
 *
 * Responsibilities (single responsibility per SOLID):
 *  - Speech-to-Text via the browser SpeechRecognition API.
 *  - Text-to-Speech via the browser SpeechSynthesis API.
 *  - Continuous listening with auto-restart.
 *  - Barge-in: user speech interrupts AI speech (speechSynthesis.cancel()).
 *
 * This class contains NO conversation logic. It never calls
 * ResponseGenerator, ConversationEngine, or any business pipeline.
 * The orchestrator (VoiceConversationController) is responsible for routing
 * transcripts into the existing conversation pipeline.
 */

export type VoiceState = 'idle' | 'listening' | 'processing' | 'speaking';

export type TranscriptListener = (transcript: string) => void;
export type VoiceListener = (state: VoiceState, transcript?: string) => void;

export interface VoiceConfig {
  userName?: string;
  language?: string;
  continuous?: boolean;
}

// Typings for the (webkit-prefixed) SpeechRecognition API.
type SpeechRecognitionConstructor = new () => SpeechRecognitionInstance;

interface SpeechRecognitionInstance {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((event: any) => void) | null;
  onerror: ((event: any) => void) | null;
  onend: ((event: Event) => void) | null;
  onstart: ((event: Event) => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}

export class VoiceManager {
  private recognition: SpeechRecognitionInstance | null = null;
  private synthesis: SpeechSynthesis | null = null;
  private config: VoiceConfig;
  private listeners: Set<VoiceListener> = new Set();
  private transcriptListeners: Set<TranscriptListener> = new Set();
  private isSpeaking = false;
  private isListening = false;
  private supported = true;

  constructor(config: VoiceConfig = {}) {
    this.config = {
      userName: 'Priya',
      language: 'en-US',
      continuous: true,
      ...config,
    };

    if (typeof window !== 'undefined') {
      this.synthesis = window.speechSynthesis ?? null;
      this.initRecognition();
    }
  }

  private initRecognition() {
    const win = window as typeof window & {
      SpeechRecognition?: SpeechRecognitionConstructor;
      webkitSpeechRecognition?: SpeechRecognitionConstructor;
    };
    const SpeechRecognitionCtor =
      win.SpeechRecognition || win.webkitSpeechRecognition;

    if (!SpeechRecognitionCtor) {
      this.supported = false;
      console.warn('SpeechRecognition API not supported in this browser.');
      return;
    }

    try {
      this.recognition = new SpeechRecognitionCtor();
      this.recognition.continuous = this.config.continuous ?? true;
      this.recognition.interimResults = true;
      this.recognition.lang = this.config.language ?? 'en-US';

      this.recognition.onstart = () => {
        this.isListening = true;
        this.updateState('listening');
      };

      this.recognition.onresult = (event: any) => {
        // Barge-in: if the AI is currently speaking, cancel TTS so the user
        // can take over the conversation naturally.
        if (this.isSpeaking) {
          this.cancelSpeech();
        }

        let finalTranscript = '';
        let interimTranscript = '';

        const results = event.results;
        const resultIndex = event.resultIndex || 0;

        for (let i = resultIndex; i < results.length; ++i) {
          const result = results[i];
          const isFinal = result.isFinal;
          const transcript = result[0]?.transcript || '';
          if (isFinal) {
            finalTranscript += transcript;
          } else {
            interimTranscript += transcript;
          }
        }

        if (finalTranscript.trim()) {
          const text = finalTranscript.trim();
          this.updateState('processing');
          this.notifyTranscript(text);
        }
      };

      this.recognition.onerror = (event: any) => {
        const error = event.error || 'unknown';
        console.error('SpeechRecognition error:', error);
        if (error === 'not-allowed') {
          this.isListening = false;
          this.updateState('idle');
        }
        // 'no-speech' and other transient errors: silently keep listening.
      };

      this.recognition.onend = () => {
        this.isListening = false;
        // Auto-restart for continuous listening, unless we just processed
        // a final transcript (processing state) or are speaking.
        if (
          this.config.continuous &&
          !this.isSpeaking &&
          this.getState() !== 'processing'
        ) {
          this.startListening();
        } else {
          this.updateState('idle');
        }
      };
    } catch (e) {
      console.error('Failed to initialize SpeechRecognition:', e);
      this.supported = false;
      this.updateState('idle');
    }
  }

  /** True if the browser supports speech recognition. */
  isSupported(): boolean {
    return this.supported;
  }

  /**
   * Start listening for voice input.
   */
  startListening(): void {
    if (!this.recognition || !this.supported) {
      console.warn('SpeechRecognition not available.');
      return;
    }
    try {
      this.recognition.start();
    } catch (e) {
      // "start" can throw if already started; ignore.
      console.warn('Failed to start recognition:', e);
    }
  }

  /**
   * Stop listening (keeps any speech synthesis running).
   */
  stopListening(): void {
    if (this.recognition) {
      try {
        this.recognition.stop();
      } catch (e) {
        // Ignore errors when stopping.
      }
    }
    this.isListening = false;
    this.updateState('idle');
  }

  /**
   * Toggle listening on/off.
   */
  toggleListening(): void {
    if (this.isListening) {
      this.stopListening();
    } else {
      this.cancelSpeech();
      this.startListening();
    }
  }

  /**
   * Speak a response using SpeechSynthesis.
   * Supports chunked utterances for long replies.
   */
  speak(text: string): void {
    if (!this.synthesis || !text.trim()) return;

    this.cancelSpeech();

    const voices = this.synthesis.getVoices();
    const preferredVoice =
      voices.find(
        (v) =>
          v.lang.startsWith(this.config.language?.substring(0, 2) || 'en') &&
          (v.name.includes('Female') || v.name.includes('female'))
      ) ||
      voices.find((v) =>
        v.lang.startsWith(this.config.language?.substring(0, 2) || 'en')
      ) ||
      voices[0];

    const speakChunk = (chunk: string) => {
      const utterance = new SpeechSynthesisUtterance(chunk);
      utterance.lang = this.config.language ?? 'en-US';
      utterance.rate = 1.0;
      utterance.pitch = 1.0;
      if (preferredVoice) utterance.voice = preferredVoice;

      utterance.onstart = () => {
        this.isSpeaking = true;
        this.updateState('speaking');
      };
      utterance.onend = () => {
        this.isSpeaking = false;
        // Continuous mode: resume listening after speaking completes.
        if (this.config.continuous) {
          this.startListening();
        } else {
          this.updateState('idle');
        }
      };
      utterance.onerror = () => {
        this.isSpeaking = false;
        this.updateState('idle');
      };

      this.synthesis!.speak(utterance);
    };

    // Split long text into chunks to avoid browser truncation.
    const chunks = chunkText(text);
    chunks.forEach(speakChunk);
  }

  /**
   * Immediately stop any ongoing AI speech (barge-in).
   */
  cancelSpeech(): void {
    if (this.synthesis) {
      this.synthesis.cancel();
    }
    this.isSpeaking = false;
  }

  /**
   * Subscribe to voice state + transcript changes.
   * Kept for backward compatibility with existing UI consumers.
   */
  subscribe(listener: VoiceListener): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  /**
   * Subscribe to final transcripts only (used by the orchestrator).
   */
  onTranscript(listener: TranscriptListener): () => void {
    this.transcriptListeners.add(listener);
    return () => this.transcriptListeners.delete(listener);
  }

  private notifyTranscript(transcript: string): void {
    this.transcriptListeners.forEach((listener) => listener(transcript));
    this.listeners.forEach((listener) => listener(this.getState(), transcript));
  }

  private updateState(state: VoiceState): void {
    this.listeners.forEach((listener) => listener(state));
  }

  /** Current voice state. */
  getState(): VoiceState {
    if (this.isSpeaking) return 'speaking';
    if (this.isListening) return 'listening';
    return 'idle';
  }

  /** Clean up resources. */
  destroy(): void {
    this.stopListening();
    this.cancelSpeech();
    this.listeners.clear();
    this.transcriptListeners.clear();
  }
}

/**
 * Splits long text into speech-friendly chunks (max ~200 chars) so the
 * browser TTS does not truncate long replies.
 */
function chunkText(text: string, max = 200): string[] {
  const trimmed = text.trim();
  if (!trimmed) return [];
  if (trimmed.length <= max) return [trimmed];

  const chunks: string[] = [];
  let remainder = trimmed;
  while (remainder.length > max) {
    const slice = remainder.slice(0, max);
    const breakAt = slice.lastIndexOf('. ');
    const cut = breakAt > max * 0.5 ? breakAt + 1 : max;
    chunks.push(remainder.slice(0, cut).trim());
    remainder = remainder.slice(cut).trim();
  }
  if (remainder) chunks.push(remainder);
  return chunks;
}

// Singleton instance (kept for existing consumers).
export const voiceManager = new VoiceManager({
  userName: 'Priya',
  continuous: true,
});
