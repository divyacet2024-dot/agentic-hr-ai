"use client";

import { useEffect, useState, useCallback } from "react";
import { Sparkles } from "lucide-react";
import { VoiceConversationController } from "../voice/VoiceConversationController";
import VoiceOrb from "./common/VoiceOrb";
import { Button } from "./ui/button";

type VoiceAssistantWidgetProps = {
  // Accept any assistant turn type so the widget works with both
  // AIAssistant (via AssistantTurn) and ConversationManager (via ManagerTurn).
  controller: VoiceConversationController<any>;
};

/**
 * VoiceAssistantWidget — glassy voice control using the animated VoiceOrb
 * (replaces the old microphone button). Delegates all behavior to the injected
 * VoiceConversationController; no business logic here.
 */
export default function VoiceAssistantWidget({ controller }: VoiceAssistantWidgetProps) {
  const [voiceState, setVoiceState] = useState(controller.getState());
  const [isSupported, setIsSupported] = useState(true);
  const [voiceError, setVoiceError] = useState<string | null>(null);

  useEffect(() => {
    const unsubscribeState = controller.onStateChange((state) => setVoiceState(state));
    const unsubscribeError = controller.onError(setVoiceError);
    setIsSupported(controller.isSupported());
    return () => {
      unsubscribeState();
      unsubscribeError();
    };
  }, [controller]);

  const toggleListening = useCallback(() => controller.toggleListening(), [controller]);
  const handleActivate = useCallback(() => controller.activate(), [controller]);

  if (!isSupported) {
    return (
      <div className="glass rounded-2xl border border-amber-500/20 p-4 text-center text-sm text-amber-300">
        Voice recognition is not supported in this browser. Please use Chrome or Edge.
      </div>
    );
  }

  const statusLabel =
    voiceState === 'idle'
      ? 'Ready'
      : voiceState === 'listening'
      ? 'Listening'
      : voiceState === 'processing'
      ? 'Thinking — tap to interrupt'
      : 'Speaking — tap to interrupt';

  return (
    <div className="glass flex items-center justify-between gap-4 rounded-2xl px-4 py-3">
      <div className="flex items-center gap-3">
        <VoiceOrb state={voiceState} onClick={toggleListening} size="md" />
        <div className="leading-tight">
          <p className="text-sm font-medium text-white">Voice Assistant</p>
          <p className="text-xs text-slate-400">{statusLabel}</p>
          {voiceError && <p role="alert" className="mt-1 text-xs text-red-400">{voiceError}</p>}
        </div>
      </div>

      {voiceState === 'speaking' || voiceState === 'processing' ? (
        <Button variant="outline" size="sm" onClick={() => controller.interruptAndListen()}>
          Interrupt and speak
        </Button>
      ) : (
        <Button variant="outline" size="sm" onClick={handleActivate} className="gap-2">
          <Sparkles className="h-4 w-4" />
          AI Greeting
        </Button>
      )}
    </div>
  );
}
