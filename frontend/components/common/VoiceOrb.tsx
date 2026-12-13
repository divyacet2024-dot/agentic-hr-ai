"use client";

import { motion, useReducedMotion } from "framer-motion";
import { Mic, Loader2, Volume2 } from "lucide-react";
import type { VoiceState } from "../../voice/VoiceManager";
import { cn } from "@/lib/utils";

type VoiceOrbProps = {
  state: VoiceState;
  onClick: () => void;
  size?: "sm" | "md" | "lg";
  className?: string;
};

const SIZE_MAP = {
  sm: "h-10 w-10",
  md: "h-14 w-14",
  lg: "h-20 w-20",
};

const STATE_CONFIG: Record<
  VoiceState,
  { label: string; ring: string; core: string; icon: React.ReactNode }
> = {
  idle: {
    label: "Click to start",
    ring: "bg-slate-500/30",
    core: "from-slate-600 to-slate-500",
    icon: <Mic className="h-5 w-5" />,
  },
  listening: {
    label: "Listening...",
    ring: "bg-red-500/40",
    core: "from-red-500 to-red-400",
    icon: <Mic className="h-5 w-5" />,
  },
  processing: {
    label: "Processing...",
    ring: "bg-amber-500/40",
    core: "from-amber-500 to-amber-400",
    icon: <Loader2 className="h-5 w-5 animate-spin" />,
  },
  speaking: {
    label: "Speaking...",
    ring: "bg-accent/40",
    core: "from-accent-500 to-primary",
    icon: <Volume2 className="h-5 w-5" />,
  },
};

/**
 * VoiceOrb — animated, glassy voice orb that replaces the microphone button.
 * Pulsing concentric rings react to the live VoiceState (idle/listening/
 * processing/speaking). Delegates interaction via onClick.
 */
export default function VoiceOrb({ state, onClick, size = "md", className }: VoiceOrbProps) {
  const reduce = useReducedMotion();
  const config = STATE_CONFIG[state];
  const isActive = state !== "idle";

  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={config.label}
      title={config.label}
      className={cn(
        "group relative grid place-items-center rounded-full outline-none transition-transform",
        "focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:ring-offset-slate-950",
        "cursor-pointer select-none",
        SIZE_MAP[size],
        className
      )}
    >
      {/* Animated concentric pulse rings */}
      {!reduce && isActive && (
        <>
          <span className={cn("absolute inset-0 rounded-full opacity-0 animate-ring-pulse", config.ring)} />
          <span
            className={cn("absolute inset-0 rounded-full opacity-0 animate-ring-pulse", config.ring)}
            style={{ animationDelay: "0.6s" }}
          />
        </>
      )}

      {/* Glow halo */}
      <span
        className={cn(
          "absolute inset-0 rounded-full transition-opacity duration-500",
          isActive ? "opacity-100" : "opacity-40 group-hover:opacity-70"
        )}
        style={{
          background: `radial-gradient(circle, ${isActive ? "rgba(255,255,255,0.25)" : "rgba(255,255,255,0.08)"}, transparent 70%)`,
        }}
      />

      {/* Core orb */}
      <motion.span
        className={cn(
          "relative z-10 grid place-items-center rounded-full bg-gradient-to-br text-white shadow-lg",
          config.core,
          size === "lg" ? "h-14 w-14" : size === "md" ? "h-10 w-10" : "h-7 w-7"
        )}
        animate={!reduce && isActive ? { scale: [1, 1.12, 1] } : {}}
        transition={{ duration: 1.6, repeat: Infinity, ease: "easeInOut" }}
      >
        {config.icon}
      </motion.span>
    </button>
  );
}
