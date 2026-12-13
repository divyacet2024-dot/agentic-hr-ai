"use client";

import Link from "next/link";
import { motion } from "framer-motion";
import {
  ArrowRight,
  Users,
  BarChart3,
  MessageSquareText,
  Sparkles,
  Zap,
  ShieldCheck,
  BrainCircuit,
} from "lucide-react";
import AppShell from "./layout/AppShell";
import GlassCard from "./common/GlassCard";
import MotionReveal from "./common/MotionReveal";
import { Button } from "./ui/button";
import { Badge } from "./ui/badge";

const KPIS = [
  { label: "Candidates processed", value: "324", delta: "+18%" },
  { label: "Shortlisted", value: "86", delta: "+14%" },
  { label: "Interview-ready", value: "47", delta: "+22%" },
  { label: "AI insights applied", value: "92%", delta: "+6%" },
];

const FEATURES = [
  {
    icon: MessageSquareText,
    title: "Conversation Engine",
    desc: "Plan hires conversationally with an AI that asks the right questions.",
    href: "/conversation",
  },
  {
    icon: BarChart3,
    title: "Analytics",
    desc: "Real-time funnel, semantic ranking, and hiring trends.",
    href: "/analytics",
  },
  {
    icon: Sparkles,
    title: "Candidate Insights",
    desc: "AI match scores and explainable recommendations.",
    href: "/candidates",
  },
];

export default function DashboardShell() {
  return (
    <AppShell>
      <div className="mx-auto max-w-[1600px] space-y-6 px-4 py-6 sm:px-6 lg:px-8">
        {/* Hero */}
        <MotionReveal>
          <section className="glass-card relative overflow-hidden rounded-4xl p-8 sm:p-12">
            <div className="pointer-events-none absolute -right-20 -top-20 h-72 w-72 rounded-full bg-secondary/20 blur-3xl" />
            <div className="pointer-events-none absolute -bottom-24 -left-16 h-72 w-72 rounded-full bg-primary/20 blur-3xl" />
            <div className="relative space-y-6">
              <Badge variant="accent" className="gap-1.5">
                <Zap className="h-3 w-3" /> Agentic HR Platform
              </Badge>
              <h1 className="max-w-3xl text-4xl font-semibold leading-tight tracking-tight text-white sm:text-5xl">
                Talent intelligence for{" "}
                <span className="text-gradient">modern hiring</span>
              </h1>
              <p className="max-w-2xl text-base leading-8 text-slate-300">
                RecruitAI orchestrates autonomous recruitment workflows — parsing resumes,
                matching candidates, ranking, explaining, scheduling interviews, and
                dispatching outreach — all from a single conversational surface.
              </p>
              <div className="flex flex-wrap items-center gap-3">
                <Button asChild variant="glow" size="lg">
                  <Link href="/conversation">
                    Start recruiting <ArrowRight className="h-4 w-4" />
                  </Link>
                </Button>
                <Button asChild variant="outline" size="lg">
                  <Link href="/analytics">
                    <BarChart3 className="h-4 w-4" /> View analytics
                  </Link>
                </Button>
              </div>
            </div>
          </section>
        </MotionReveal>

        {/* KPI row */}
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {KPIS.map((kpi, i) => (
            <MotionReveal key={kpi.label} delay={0.05 * i}>
              <GlassCard hover className="p-5">
                <p className="text-sm text-slate-400">{kpi.label}</p>
                <div className="mt-3 flex items-end gap-3">
                  <p className="text-3xl font-semibold text-white">{kpi.value}</p>
                  <Badge variant="success">{kpi.delta}</Badge>
                </div>
              </GlassCard>
            </MotionReveal>
          ))}
        </div>

        {/* Feature grid */}
        <div className="grid gap-6 lg:grid-cols-3">
          {FEATURES.map((f, i) => {
            const Icon = f.icon;
            return (
              <MotionReveal key={f.title} delay={0.05 * i}>
                <Link href={f.href} className="block h-full">
                  <GlassCard hover className="flex h-full flex-col p-6">
                    <div className="mb-4 grid h-12 w-12 place-items-center rounded-2xl bg-gradient-to-br from-primary/25 to-secondary/25 text-primary-300">
                      <Icon className="h-6 w-6" />
                    </div>
                    <h3 className="text-lg font-semibold text-white">{f.title}</h3>
                    <p className="mt-2 flex-1 text-sm leading-6 text-slate-400">{f.desc}</p>
                    <span className="mt-4 inline-flex items-center gap-1 text-sm font-medium text-primary-300">
                      Explore <ArrowRight className="h-4 w-4" />
                    </span>
                  </GlassCard>
                </Link>
              </MotionReveal>
            );
          })}
        </div>

        {/* Trust / capabilities strip */}
        <MotionReveal delay={0.1}>
          <div className="grid gap-4 sm:grid-cols-3">
            {[
              { icon: BrainCircuit, label: "Multi-agent orchestration" },
              { icon: ShieldCheck, label: "Zero-knowledge PII safety" },
              { icon: Users, label: "Role-based access control" },
            ].map((item) => {
              const Icon = item.icon;
              return (
                <div key={item.label} className="glass flex items-center gap-3 rounded-2xl px-5 py-4">
                  <Icon className="h-5 w-5 shrink-0 text-accent-300" />
                  <span className="text-sm text-slate-300">{item.label}</span>
                </div>
              );
            })}
          </div>
        </MotionReveal>
      </div>
    </AppShell>
  );
}
