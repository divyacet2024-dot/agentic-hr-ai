'use client';

import { useEffect, useState, useCallback } from 'react';
import { VoiceState } from '../voice/VoiceManager';
import { VoiceConversationController } from '../voice/VoiceConversationController';

type VoiceAssistantWidgetProps = {
  controller: VoiceConversationController;
};

/**
 * VoiceAssistantWidget
 * A "dumb" UI component for the voice assistant. It renders the four
 * microphone states (Idle / Listening / Processing / Speaking), a mic
 * toggle button, and an activate (auto-greeting) button. All behavior is
 * delegated to the injected VoiceConversationController.
 */
export default function VoiceAssistantWidget({ controller }: VoiceAssistantWidgetProps) {
  const [voiceState, setVoiceState] = useState<VoiceState>(controller.getState());
  const [isSupported, setIsSupported] = useState(true);

  // Subscribe to controller state changes.
  useEffect(() => {
    const unsub = controller.onStateChange((state) => setVoiceState(state));
    setIsSupported(controller.isSupported());
    return unsub;
  }, [controller]);

  // Toggle listening.
  const toggleListening = useCallback(() => {
    controller.toggleListening();
  }, [controller]);

  // Activate the assistant (auto-greeting on first activation).
  const handleActivate = useCallback(() => {
    controller.activate();
  }, [controller]);

  const getButtonStyles = () => {
    switch (voiceState) {
      case 'listening':
        return 'bg-red-500/20 border-red-400/40 text-red-300 animate-pulse';
      case 'processing':
        return 'bg-yellow-500/20 border-yellow-400/40 text-yellow-300';
      case 'speaking':
        return 'bg-blue-500/20 border-blue-400/40 text-blue-300';
      default:
        return 'border-white/10 bg-slate-900/80 text-slate-400 hover:text-white';
    }
  };

  const getStatusLabel = () => {
    switch (voiceState) {
      case 'idle':
        return 'Click to start';
      case 'listening':
        return 'Listening...';
      case 'processing':
        return 'Processing...';
      case 'speaking':
        return 'Speaking...';
    }
  };

  const getMicrophoneIcon = () => {
    switch (voiceState) {
      case 'listening':
        return (
          <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M19 11a7 7 0 01-7 7m0 0a7 7 0 01-7-7m7 7v4m0 0H8m4 0h4m-4-8a3 3 0 01-3-3V5a3 3 0 116 0v6a3 3 0 01-3 3z" />
          </svg>
        );
      case 'speaking':
        return (
          <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M15.536 8.464a5 5 0 010 7.072m2.828-9.9a9 9 0 010 12.728M5.586 15H4a1 1 0 01-1-1v-4a1 1 0 011-1h1.586l4.707-4.707C10.923 3.663 12 4.109 12 5v14c0 .891-1.077 1.337-1.707.707L5.586 15z" />
          </svg>
        );
      default:
        return (
          <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M19 11a7 7 0 01-7 7m0 0a7 7 0 01-7-7m7 7v4m0 0H8m4 0h4m-4-8a3 3 0 01-3-3V5a3 3 0 116 0v6a3 3 0 01-3 3z" />
          </svg>
        );
    }
  };

  if (!isSupported) {
    return (
      <div className="rounded-3xl border border-yellow-500/20 bg-yellow-500/5 p-4 text-center">
        <p className="text-xs text-yellow-300">
          Voice recognition is not supported in this browser. Please use Chrome or Edge.
        </p>
      </div>
    );
  }

  return (
    <div className="flex items-center gap-3">
      {/* Microphone toggle button */}
      <button
        onClick={toggleListening}
        className={`flex items-center gap-2 rounded-3xl border px-4 py-2 text-sm font-medium transition ${getButtonStyles()}`}
        title={getStatusLabel()}
      >
        {getMicrophoneIcon()}
        <span className="hidden sm:inline">{getStatusLabel()}</span>
      </button>

      {/* Activate / auto-greeting button */}
      <button
        onClick={handleActivate}
        className="rounded-3xl border border-white/10 bg-slate-900/80 px-4 py-2 text-sm font-medium text-slate-400 transition hover:border-indigo-400/40 hover:text-indigo-300"
        title="AI Greeting"
      >
        <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
          <path strokeLinecap="round" strokeLinejoin="round" d="M8 12h.01M12 12h.01M16 12h.01M21 12c0 4.418-4.03 8-9 8a9.863 9.863 0 01-4.255-.949L3 20l1.395-3.72C3.512 15.042 3 13.574 3 12c0-4.418 4.03-8 9-8s9 3.582 9 8z" />
        </svg>
      </button>

      {/* Voice state indicator */}
      <div className="flex items-center gap-2">
        <div
          className={`h-2 w-2 rounded-full ${
            voiceState === 'listening'
              ? 'bg-red-400 animate-pulse'
              : voiceState === 'speaking'
              ? 'bg-blue-400 animate-pulse'
              : voiceState === 'processing'
              ? 'bg-yellow-400 animate-pulse'
              : 'bg-slate-600'
          }`}
        />
        <span className="text-xs text-slate-500">
          {voiceState === 'idle'
            ? 'Ready'
            : voiceState === 'listening'
            ? 'Listening'
            : voiceState === 'processing'
            ? 'Thinking'
            : 'Speaking'}
        </span>
      </div>
    </div>
  );
}
