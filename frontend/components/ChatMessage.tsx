"use client";

import { motion, AnimatePresence, useReducedMotion } from "framer-motion";
import { Sparkles } from "lucide-react";
import { cn } from "@/lib/utils";

type Message = {
  role: 'assistant' | 'user' | 'system';
  text: string;
};

export default function ChatMessage({ message }: { message: Message }) {
  const isAssistant = message.role === 'assistant';
  const reduce = useReducedMotion();

  return (
    <AnimatePresence>
      <motion.div
        initial={reduce ? { opacity: 0 } : { opacity: 0, y: 12, scale: 0.98 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        exit={reduce ? { opacity: 0 } : { opacity: 0, y: -8 }}
        transition={{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }}
        className={cn(
          "flex w-full gap-3",
          !isAssistant && "flex-row-reverse"
        )}
      >
        {/* Avatar orb */}
        <div
          className={cn(
            "grid h-9 w-9 shrink-0 place-items-center rounded-full",
            isAssistant
              ? "bg-gradient-to-br from-primary via-secondary to-accent shadow-glow"
              : "bg-slate-700"
          )}
        >
          {isAssistant ? (
            <Sparkles className="h-4 w-4 text-white" />
          ) : (
            <span className="text-xs font-bold text-white">You</span>
          )}
        </div>

        {/* Bubble */}
        <div
          className={cn(
            "max-w-[80%] rounded-3xl px-5 py-4 text-sm leading-7",
            isAssistant
              ? "glass-card rounded-tl-md text-slate-200"
              : "rounded-tr-md bg-gradient-to-br from-primary to-secondary text-white shadow-glow"
          )}
        >
          <p className={cn("mb-1 text-[11px] uppercase tracking-[0.2em]", isAssistant ? "text-slate-400" : "text-white/70")}>
            {isAssistant ? 'RecruitAI' : 'You'}
          </p>
          <p className="whitespace-pre-wrap">{message.text}</p>
        </div>
      </motion.div>
    </AnimatePresence>
  );
}
