"use client";

import { cn } from "@/lib/utils";

type AITypingIndicatorProps = {
  label?: string;
  className?: string;
};

/**
 * AITypingIndicator — animated "thinking" indicator with step-by-step dots.
 * Used to signal the assistant is processing.
 */
export default function AITypingIndicator({ label = "RecruitAI is thinking", className }: AITypingIndicatorProps) {
  return (
    <div className={cn("flex items-center gap-3 rounded-2xl px-4 py-3", className)}>
      <div className="flex items-center gap-1.5" aria-hidden="true">
        {[0, 1, 2].map((i) => (
          <span
            key={i}
            className="h-2 w-2 rounded-full bg-gradient-to-br from-primary-400 to-secondary-400 animate-thinking-dot"
            style={{ animationDelay: `${i * 0.15}s` }}
          />
        ))}
      </div>
      <span className="text-sm text-slate-400">{label}</span>
    </div>
  );
}
