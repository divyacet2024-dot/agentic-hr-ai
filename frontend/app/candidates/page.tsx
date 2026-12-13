import { Suspense } from "react";
import CandidatePoolWorkspace from "@/components/candidates/CandidatePoolWorkspace";

export const metadata = {
  title: "Candidates · RecruitAI OS",
  description: "Persistent candidate search, shortlist, and recruitment workflow.",
};

export default function CandidatesPage() {
  return <Suspense fallback={<div className="grid min-h-screen place-items-center text-slate-300">Loading candidate pool…</div>}><CandidatePoolWorkspace /></Suspense>;
}
