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
 *
 * SpeechRecognition fixes:
 *  - continuous = true, interimResults = true.
 *  - Robust onerror handling for permission / no-speech / aborted / network.
 *  - Auto-restart on onend (unless stopped intentionally) for a continuous loop.
 *  - Interim transcript accumulation.
 *
 * SpeechSynthesis fixes:
 *  - Load voices via the `voiceschanged` event (Chrome may populate late).
 *  - Reliable voice selection (prefer en-* voices).
 *  - Chunked speak with proper queueing (no cancel() between chunks).
 *  - Chrome resume()/pause() workaround for the 15s pause bug.
 *  - onEnd callback so the orchestrator can re-start listening automatically.
 */

export type VoiceState = 'idle' | 'listening' | 'processing' | 'speaking';

export type TranscriptListener = (transcript: string) => void;
export type VoiceListener = (state: VoiceState, transcript?: string) => void;
export type VoiceErrorListener = (message: string) => void;
/** Fired when the AI has finished speaking (used to auto-start listening). */
export type SpeechEndListener = () => void;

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
  maxAlternatives: number;
  onresult: ((event: any) => void) | null;
  onerror: ((event: any) => void) | null;
  onend: ((event: Event) => void) | null;
  onstart: ((event: Event) => void) | null;
  onaudiostart: ((event: Event) => void) | null;
  onspeechstart: ((event: Event) => void) | null;
  onspeechend: ((event: Event) => void) | null;
  onaudioend: ((event: Event) => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}

const INITIAL_RESTART_DELAY_MS = 500;
const MAX_RESTART_DELAY_MS = 8_000;
const MAX_RESTART_ATTEMPTS = 5;
const MAX_SPEECH_CHUNK_RETRIES = 1;

export class VoiceManager {
  private recognition: SpeechRecognitionInstance | null = null;
  private synthesis: SpeechSynthesis | null = null;
  private config: VoiceConfig;
  private listeners: Set<VoiceListener> = new Set();
  private transcriptListeners: Set<TranscriptListener> = new Set();
  private errorListeners: Set<VoiceErrorListener> = new Set();
  private speechEndListeners: Set<SpeechEndListener> = new Set();

  private isSpeaking = false;
  private isListening = false;
  private isStarting = false;
  private isStopping = false;
  private startAfterStop = false;
  private supported = true;
  /** A denied browser permission is terminal until the user changes site settings. */
  private microphonePermissionDenied = false;
  private shouldRestart = false;
  private voices: SpeechSynthesisVoice[] = [];
  private voicesLoaded = false;
  private interimTranscript = '';
  private finalTranscript = '';
  private transcriptDelivered = false;
  private restartTimer: ReturnType<typeof setTimeout> | null = null;
  private restartAttempts = 0;
  private speechToken = 0;
  private activeSpeechResolve: (() => void) | null = null;
  private activeSpeechReject: ((error: Error) => void) | null = null;

  constructor(config: VoiceConfig = {}) {
    this.config = {
      userName: '',
      language: 'en-US',
      continuous: true,
      ...config,
    };

    if (typeof window !== 'undefined') {
      this.synthesis = window.speechSynthesis ?? null;
      this.initSynthesis();
      this.initRecognition();
    }
  }

  // ====================== SPEECH SYNTHESIS ======================

  private initSynthesis(): void {
    if (!this.synthesis) {
      console.warn('[Speech] SpeechSynthesis API not supported in this browser.');
      return;
    }

    // Load voices (Chrome may populate them asynchronously).
    const loadVoices = () => {
      this.voices = this.synthesis!.getVoices();
      this.voicesLoaded = this.voices.length > 0;
      if (this.voicesLoaded) {
        console.log('[Speech] Voices loaded:', this.voices.length, 'voices');
      }
    };

    loadVoices();
    if (this.synthesis.onvoiceschanged !== undefined) {
      this.synthesis.onvoiceschanged = loadVoices;
    }
    // Some browsers support addEventListener('voiceschanged').
    this.synthesis.addEventListener?.('voiceschanged', loadVoices);
  }

  private pickVoice(): SpeechSynthesisVoice | null {
    const langPrefix = this.config.language?.substring(0, 2) || 'en';
    const preferred = this.voices.find(
      (v) => v.lang.toLowerCase().startsWith(langPrefix) && v.localService
    );
    const fallback = this.voices.find((v) => v.lang.toLowerCase().startsWith(langPrefix));
    const anyVoice = this.voices[0];
    return preferred || fallback || anyVoice || null;
  }

  /**
   * Speak a response using SpeechSynthesis.
   * Returns a Promise that resolves when all chunks have finished speaking.
   */
  speak(text: string): Promise<void> {
    if (!this.synthesis || !text.trim()) {
      console.warn('[Speech] speak: no text or synthesis not available');
      return Promise.resolve();
    }

    console.log('[Speech] speaking:', text.substring(0, 60) + (text.length > 60 ? '...' : ''));

    // Cancel any ongoing speech first. Cancellation settles its pending
    // promise and invalidates all of its queued utterance callbacks.
    this.cancelSpeech();
    const speechToken = this.speechToken;

    const voice = this.pickVoice();
    console.log('[Speech] using voice:', voice?.name || 'default');

    const chunks = chunkText(text);
    console.log('[Speech] chunked into', chunks.length, 'parts');

    return new Promise<void>((resolve, reject) => {
      let settled = false;
      const finish = () => {
        if (settled) return;
        settled = true;
        if (this.activeSpeechResolve === finish) {
          this.activeSpeechResolve = null;
          this.activeSpeechReject = null;
        }
        resolve();
      };
      const fail = (error: Error) => {
        if (settled) return;
        settled = true;
        if (this.activeSpeechReject === fail) {
          this.activeSpeechResolve = null;
          this.activeSpeechReject = null;
        }
        reject(error);
      };

      this.activeSpeechResolve = finish;
      this.activeSpeechReject = fail;

      const speakChunkInOrder = (index: number, attempt = 0) => {
        if (speechToken !== this.speechToken) {
          finish();
          return;
        }

        if (index >= chunks.length) {
          this.isSpeaking = false;
          this.updateState('idle');
          this.notifySpeechEnd();
          finish();
          return;
        }

        const utterance = new SpeechSynthesisUtterance(chunks[index]);
        utterance.lang = this.config.language ?? 'en-US';
        utterance.rate = 1.0;
        utterance.pitch = 1.0;
        if (voice) utterance.voice = voice;

        utterance.onstart = () => {
          if (speechToken !== this.speechToken) return;
          console.log('[Speech] TTS start (chunk', index + 1, ')');
          this.isSpeaking = true;
          this.updateState('speaking');
        };

        utterance.onend = () => {
          if (speechToken !== this.speechToken) {
            finish();
            return;
          }
          console.log('[Speech] TTS end (chunk', index + 1, ')');
          this.pauseThenResume();
          speakChunkInOrder(index + 1);
        };

        utterance.onerror = (e) => {
          if (speechToken !== this.speechToken) {
            finish();
            return;
          }
          const errorCode = e.error || 'unknown';
          console.error('[Speech] TTS error:', errorCode);
          if (errorCode === 'canceled' || errorCode === 'interrupted') {
            this.isSpeaking = false;
            this.updateState(this.isListening ? 'listening' : 'idle');
            fail(new Error(`Speech playback was ${errorCode}.`));
            return;
          }
          if (attempt < MAX_SPEECH_CHUNK_RETRIES) {
            console.warn('[Speech] Retrying failed chunk:', index + 1);
            setTimeout(() => speakChunkInOrder(index, attempt + 1), 150);
            return;
          }
          this.isSpeaking = false;
          this.updateState(this.isListening ? 'listening' : 'idle');
          fail(new Error(`Speech playback failed on chunk ${index + 1} (${errorCode}).`));
        };

        try {
          this.synthesis!.speak(utterance);
        } catch (error) {
          console.error('[Speech] TTS start failed:', error);
          this.isSpeaking = false;
          this.updateState(this.isListening ? 'listening' : 'idle');
          fail(error instanceof Error ? error : new Error('Speech playback could not start.'));
        }
      };

      speakChunkInOrder(0);
    });
  }

  /**
   * Chrome workaround: speechSynthesis pauses after ~15s of continuous speech.
   * Pausing then resuming keeps the engine alive between chunks.
   */
  private pauseThenResume(): void {
    if (!this.synthesis) return;
    try {
      this.synthesis.pause();
      this.synthesis.resume();
    } catch (e) {
      // Non-fatal.
    }
  }

  /**
   * Immediately stop any ongoing AI speech (barge-in).
   */
  cancelSpeech(): void {
    this.speechToken += 1;
    if (this.synthesis) {
      this.synthesis.cancel();
    }
    this.isSpeaking = false;
    const rejectSpeech = this.activeSpeechReject;
    this.activeSpeechResolve = null;
    this.activeSpeechReject = null;
    rejectSpeech?.(new Error('Speech playback was canceled.'));
    this.updateState(this.isListening ? 'listening' : 'idle');
  }

  // ====================== SPEECH RECOGNITION ======================

private initRecognition(): void {
  const win = window as typeof window & {
    SpeechRecognition?: SpeechRecognitionConstructor;
    webkitSpeechRecognition?: SpeechRecognitionConstructor;
  };

  const SpeechRecognitionCtor =
    win.SpeechRecognition || win.webkitSpeechRecognition;

  if (!SpeechRecognitionCtor) {
    this.supported = false;
    console.warn('[Speech] SpeechRecognition API not supported.');
    return;
  }

  try {
    this.recognition = new SpeechRecognitionCtor();

    this.recognition.continuous = this.config.continuous ?? true;
    this.recognition.interimResults = true;
    this.recognition.lang = this.config.language ?? 'en-US';
    this.recognition.maxAlternatives = 1;

    console.log('[Speech] 🎤 SpeechRecognition initialized:', {
      constructor: SpeechRecognitionCtor.name || 'SpeechRecognition',
      continuous: this.recognition.continuous,
      interimResults: this.recognition.interimResults,
      lang: this.recognition.lang,
      maxAlternatives: this.recognition.maxAlternatives,
    });

    this.recognition.onstart = () => {
      console.log('[Speech] 🎤 recognition started');
      this.isStarting = false;
      this.isStopping = false;
      this.isListening = true;
      this.updateState('listening');
    };

    this.recognition.onaudiostart = () => {
      console.log('[Speech] 🔊 microphone audio started');
    };

    this.recognition.onspeechstart = () => {
      console.log('[Speech] 🗣️ USER SPEECH DETECTED');
    };

    this.recognition.onresult = (event: any) => {
      let interim = '';
      let finalText = '';

      for (
        let i = event.resultIndex;
        i < event.results.length;
        i++
      ) {
        const result = event.results[i];

        const transcript =
          result?.[0]?.transcript?.trim() || '';

        if (!transcript) continue;

        if (result.isFinal) {
          finalText += ` ${transcript}`;
        } else {
          interim += ` ${transcript}`;
        }
      }

      interim = interim.trim();
      finalText = finalText.trim();

      if (interim) {
        console.log('[Speech] 🟡 interim:', interim);

        this.interimTranscript = interim;

        this.listeners.forEach((listener) =>
          listener('listening', interim)
        );
      }

      if (finalText) {
        console.log('[Speech] 🟢 final:', finalText);
        this.finalTranscript = `${this.finalTranscript} ${finalText}`.trim();
        this.completeTranscript();
      }
    };

    this.recognition.onspeechend = () => {
      console.log('[Speech] 🗣️ USER STOPPED SPEAKING');

      // Chrome has finished this speech segment.
      // Wait for onend, then send the complete transcript.
    };

    this.recognition.onaudioend = () => {
      console.log('[Speech] 🔇 microphone audio ended');
    };

    this.recognition.onerror = (event: any) => {
      const error = event?.error || 'unknown';

      console.warn('[Speech] ⚠️ recognition error:', error);
      const userMessage = this.getRecognitionErrorMessage(error);
      if (userMessage) {
        this.errorListeners.forEach((listener) => listener(userMessage));
      }

      this.isListening = false;
      this.isStarting = false;

      if (
        error === 'not-allowed' ||
        error === 'service-not-allowed'
      ) {
        console.error(
          '[Speech] ❌ Microphone permission denied. Check browser permissions.'
        );

        this.microphonePermissionDenied = true;
        this.shouldRestart = false;
        this.updateState('idle');
        return;
      }

      if (error === 'audio-capture') {
        console.error(
          '[Speech] ❌ Microphone/audio capture failed. Check if microphone is in use by another app.'
        );

        this.shouldRestart = false;
        this.updateState('idle');
        return;
      }

      if (error === 'network') {
        console.warn(
          '[Speech] ⚠️ Browser SpeechRecognition network error. Chrome cannot reach the Google speech recognition service. This is typically caused by: (1) no internet connection, (2) firewall/VPN blocking Google services, (3) ad blocker or privacy extension blocking the request, or (4) corporate security policy. SpeechRecognition requires internet access to Google servers and cannot work offline.'
        );

        // Keep the listening loop eligible to restart after a transient network failure.
        this.updateState('idle');
        return;
      }

      if (error === 'no-speech') {
        console.log(
          '[Speech] No speech detected — keeping assistant ready.'
        );

        this.updateState('idle');
        return;
      }

      if (error === 'aborted') {
        console.log('[Speech] Recognition aborted.');

        this.updateState('idle');
        return;
      }

      this.updateState('idle');
    };

    this.recognition.onend = () => {
      console.log('[Speech] 🔚 recognition ended');
      const shouldRetry =
        this.shouldRestart &&
        !this.isStopping &&
        !this.transcriptDelivered;
      const shouldStartAfterStop =
        this.startAfterStop &&
        this.shouldRestart &&
        !this.transcriptDelivered;

      this.isStarting = false;
      this.isListening = false;
      this.isStopping = false;
      this.startAfterStop = false;

      const completedTranscript =
        this.finalTranscript.trim();

      if (completedTranscript && !this.transcriptDelivered) {
        this.completeTranscript();
      } else {
        if (!this.transcriptDelivered) {
          console.log('[Speech] No transcript from this listening session.');
          this.updateState('idle');
        }

        // A continuous recognition session may end after silence or an
        // implementation-specific browser timeout. Restart only when this
        // manager still owns the listening loop and no user turn was emitted.
        if (shouldStartAfterStop) {
          this.startListening(true);
        } else if (shouldRetry) {
          this.scheduleRestart();
        }
      }

      this.finalTranscript = '';
      this.interimTranscript = '';

    };

  } catch (error) {
    console.error(
      '[Speech] Failed to initialize SpeechRecognition:',
      error
    );

    this.supported = false;
    this.updateState('idle');
  }
}
 startListening(isRetry = false): void {
  if (!this.recognition || !this.supported) {
    console.warn(
      '[Speech] SpeechRecognition is unavailable.'
    );
    return;
  }

  if (this.microphonePermissionDenied) {
    // Avoid a retry loop after the browser has explicitly denied access.
    this.shouldRestart = false;
    this.updateState('idle');
    return;
  }

  if (this.isListening) {
    console.log(
      '[Speech] Already listening — ignoring start.'
    );
    return;
  }

  if (this.isStarting) {
    console.log(
      '[Speech] Recognition is already starting — ignoring duplicate start.'
    );
    return;
  }

  if (this.isStopping) {
    console.log('[Speech] Recognition is stopping — queuing one start for onend.');
    this.shouldRestart = true;
    this.startAfterStop = true;
    return;
  }

  this.shouldRestart = true;
  this.isStarting = true;

  if (!isRetry) {
    this.restartAttempts = 0;
  }

  this.clearRestartTimer();
  this.finalTranscript = '';
  this.interimTranscript = '';
  this.transcriptDelivered = false;

  if (typeof navigator !== 'undefined' && navigator.permissions) {
    navigator.permissions.query({ name: 'microphone' as PermissionName }).then((result) => {
      console.log('[Speech] 🎙️ Microphone permission state:', result.state);
    }).catch(() => {
      console.log('[Speech] 🎙️ Microphone permission: unable to query (not supported or not granted yet)');
    });
  }

  try {
    console.log('[Speech] 🎤 START LISTENING', {
      lang: this.config.language ?? 'en-US',
      continuous: this.recognition.continuous,
      interimResults: this.recognition.interimResults,
    });

    this.recognition.start();
  } catch (error) {
    console.warn(
      '[Speech] start() failed:',
      error
    );

    this.isStarting = false;
    this.shouldRestart = false;
    this.errorListeners.forEach((listener) =>
      listener('The microphone could not start. Check browser microphone permissions and try again.')
    );
    this.updateState('idle');
  }
}

  /**
   * Stop listening (keeps any speech synthesis running).
   */
  stopListening(): void {
  console.log('[Speech] 🛑 STOP LISTENING');

  const wasActive = this.isListening || this.isStarting;
  this.shouldRestart = false;
  this.isStarting = false;
  this.startAfterStop = false;
  this.clearRestartTimer();

  if (this.recognition && wasActive) {
    this.isStopping = true;
    try {
      this.recognition.stop();
    } catch (error) {
      console.warn(
        '[Speech] Error stopping recognition:',
        error
      );
      this.isStopping = false;
      this.isListening = false;
      this.updateState('idle');
    }
  }

  if (!this.isStopping) {
    this.isListening = false;
    this.updateState('idle');
  }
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
   * Subscribe to voice state + transcript changes.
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

  onError(listener: VoiceErrorListener): () => void {
    this.errorListeners.add(listener);
    return () => this.errorListeners.delete(listener);
  }

  /**
   * Subscribe to when AI speech finishes (orchestrator uses this to
   * automatically start listening again for the continuous loop).
   */
  onSpeechEnd(listener: SpeechEndListener): () => void {
    this.speechEndListeners.add(listener);
    return () => this.speechEndListeners.delete(listener);
  }

  private completeTranscript(): void {
    if (this.transcriptDelivered) return;

    const transcript = this.finalTranscript.trim();
    if (!transcript) return;

    this.transcriptDelivered = true;
    this.shouldRestart = false;
    this.restartAttempts = 0;
    this.clearRestartTimer();
    console.log('[Speech] ✅ COMPLETE USER TURN:', transcript);
    this.updateState('processing');
    this.notifyTranscript(transcript);
  }

  private scheduleRestart(): void {
    if (this.restartTimer || this.isStarting || this.isListening) return;

    if (this.restartAttempts >= MAX_RESTART_ATTEMPTS) {
      console.log('[Speech] Recognition retry limit reached; listening is idle.');
      this.shouldRestart = false;
      this.updateState('idle');
      return;
    }

    this.restartAttempts += 1;
    const delay = Math.min(
      INITIAL_RESTART_DELAY_MS * 2 ** (this.restartAttempts - 1),
      MAX_RESTART_DELAY_MS
    );

    this.restartTimer = setTimeout(() => {
      this.restartTimer = null;
      if (this.shouldRestart && !this.isListening && !this.isStarting && !this.isStopping) {
        console.log('[Speech] Restarting continuous listening session.');
        this.startListening(true);
      }
    }, delay);
  }

  private clearRestartTimer(): void {
    if (!this.restartTimer) return;
    clearTimeout(this.restartTimer);
    this.restartTimer = null;
  }

  private notifyTranscript(transcript: string): void {
    this.transcriptListeners.forEach((listener) => listener(transcript));
    this.listeners.forEach((listener) => listener(this.getState(), transcript));
  }

  private getRecognitionErrorMessage(error: string): string | null {
    switch (error) {
      case 'not-allowed':
      case 'service-not-allowed':
        return 'Microphone access was denied. Allow microphone access for this site in your browser settings, then try again.';
      case 'audio-capture':
        return 'No microphone is available. Connect or enable a microphone, then try again.';
      case 'network':
        return 'Voice recognition could not reach the browser speech service. Check your internet connection or use the text chat.';
      case 'no-speech':
      case 'aborted':
        return null;
      default:
        return `Voice recognition failed (${error}). Try again or use the text chat.`;
    }
  }

  private notifySpeechEnd(): void {
    this.speechEndListeners.forEach((listener) => listener());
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

  /** Whether the browser supports speech recognition. */
  isSupported(): boolean {
    return this.supported;
  }

  /** Clean up resources. */
  destroy(): void {
    this.stopListening();
    this.cancelSpeech();
    this.listeners.clear();
    this.transcriptListeners.clear();
    this.errorListeners.clear();
    this.speechEndListeners.clear();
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

// Singleton instance (no hardcoded 'Priya').
export const voiceManager = new VoiceManager({
  userName: '',
  continuous: true,
});
