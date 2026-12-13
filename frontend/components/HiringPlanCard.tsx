"use client";

import { motion } from "framer-motion";
import { CheckCircle2 } from "lucide-react";
import GlassCard from "./common/GlassCard";
import MotionReveal from "./common/MotionReveal";

type HiringPlan = {
  role: string;
  experience: string;
  location: string;
  cgpa: string;
  openings: string;
  workMode: string;
};

export default function HiringPlanCard({ plan }: { plan: HiringPlan }) {
  return (
    <MotionReveal>
      <GlassCard className="border border-primary/20 p-6">
        <div className="mb-4 flex items-center justify-between gap-4">
          <div>
            <p className="text-sm uppercase tracking-[0.2em] text-primary-300/80">Hiring plan</p>
            <h3 className="mt-2 text-xl font-semibold text-white">Ready for confirmation</h3>
          </div>
          <CheckCircle2 className="h-8 w-8 text-emerald-400" />
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          {Object.entries(plan).map(([label, value], i) => (
            <motion.div
              key={label}
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: 0.05 * i, duration: 0.3 }}
              className="glass rounded-2xl px-4 py-3"
            >
              <p className="text-[11px] uppercase tracking-[0.2em] text-slate-400">
                {label.replace(/([A-Z])/g, ' $1')}
              </p>
              <p className="mt-1 text-base font-semibold text-white">{value || 'Not specified'}</p>
            </motion.div>
          ))}
        </div>
      </GlassCard>
    </MotionReveal>
  );
}
