"use client";

import { motion } from "framer-motion";
import { Check, Loader2 } from "lucide-react";
import { cn } from "@/lib/utils";

type PlanStep = {
  title: string;
  description: string;
};

const planSteps: PlanStep[] = [
  { title: 'Understanding Requirements', description: 'Capture role and hiring constraints before planning.' },
  { title: 'Collect Missing Information', description: 'Ask one follow-up question at a time.' },
  { title: 'Create Hiring Plan', description: 'Assemble the hiring brief and next actions.' },
  { title: 'Waiting for Confirmation', description: 'Hold until recruiter confirms the plan.' },
];

export default function PlanTimeline({ currentStep }: { currentStep: number }) {
  return (
    <div className="glass-card rounded-2xl p-5">
      <p className="text-sm uppercase tracking-[0.2em] text-primary-300/80">Planning workflow</p>
      <p className="mt-2 text-sm leading-6 text-slate-400">
        Hiring request detected. These steps show progress through the recruitment plan.
      </p>

      <div className="mt-4 space-y-3">
        {planSteps.map((step, index) => {
          const completed = index < currentStep;
          const active = index === currentStep;
          return (
            <motion.div
              key={step.title}
              initial={{ opacity: 0, x: -8 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ delay: 0.05 * index, duration: 0.3 }}
              className={cn(
                "flex items-start gap-3 rounded-2xl border p-4 transition-colors",
                completed && "border-emerald-500/25 bg-emerald-500/5",
                active && "border-primary/30 bg-primary/10",
                !completed && !active && "border-white/5 bg-slate-950/40"
              )}
            >
              <div
                className={cn(
                  "grid h-8 w-8 shrink-0 place-items-center rounded-xl text-sm font-semibold",
                  completed && "bg-emerald-500 text-slate-950",
                  active && "bg-gradient-to-br from-primary to-secondary text-white",
                  !completed && !active && "bg-slate-800 text-slate-400"
                )}
              >
                {completed ? <Check className="h-4 w-4" /> : active ? <Loader2 className="h-4 w-4 animate-spin" /> : index + 1}
              </div>
              <div>
                <p className={cn("text-sm font-medium", completed ? "text-emerald-200" : active ? "text-primary-200" : "text-slate-400")}>
                  {step.title}
                </p>
                {active && <p className="mt-1 text-xs leading-5 text-slate-400">{step.description}</p>}
              </div>
            </motion.div>
          );
        })}
      </div>
    </div>
  );
}
