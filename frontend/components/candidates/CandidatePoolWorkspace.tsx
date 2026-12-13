"use client";

import { FormEvent, ReactNode, useCallback, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { BriefcaseBusiness, CheckCircle2, ChevronRight, CircleAlert, FileUp, Loader2, Users } from "lucide-react";

import AppShell from "@/components/layout/AppShell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useAuth } from "@/contexts/AuthContext";
import {
  candidatePoolApi, Candidate, CandidatePoolApiError, ExistingResumeImportResult, HiringRequirementInput,
  RecruitmentEntry, RecruitmentStatus, ShortlistEntry,
} from "@/services/CandidatePoolAPI";
import CandidateIntakePanel from "@/components/candidates/CandidateIntakePanel";
import InterviewWorkflowPanel from "@/components/candidates/InterviewWorkflowPanel";

const PIPELINE_STATUSES: RecruitmentStatus[] = [
  "shortlisted", "interview_pending", "interview_scheduled", "interviewed", "selected", "rejected", "withdrawn",
];

const EMPTY_REQUIREMENT: HiringRequirementInput = {
  job_role: "", job_description: "", is_public: false, required_skills: [], minimum_experience_years: undefined, location: "",
  education: "", minimum_cgpa: undefined, requested_count: undefined,
};

function errorMessage(error: unknown) {
  return error instanceof CandidatePoolApiError ? error.message : "Something went wrong. Please try again.";
}

function toNumber(value: string) {
  return value.trim() === "" ? undefined : Number(value);
}

function experienceText(experience: string[]) {
  return experience?.length ? experience.join(" · ") : "Not specified";
}

export default function CandidatePoolWorkspace() {
  const { user, isLoading: authLoading } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const [requirement, setRequirement] = useState<HiringRequirementInput>(EMPTY_REQUIREMENT);
  const [requirementId, setRequirementId] = useState<string | null>(params.get("requirement"));
  const [results, setResults] = useState<Candidate[]>([]);
  const [shortlist, setShortlist] = useState<ShortlistEntry[]>([]);
  const [pipeline, setPipeline] = useState<RecruitmentEntry[]>([]);
  const [profile, setProfile] = useState<Candidate | null>(null);
  const [loading, setLoading] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [scheduleId, setScheduleId] = useState<string | null>(null);
  const [scheduleAt, setScheduleAt] = useState("");
  const [importSummary, setImportSummary] = useState<ExistingResumeImportResult | null>(null);

  const hasAccess = user?.role === "admin" || user?.role === "hr_manager";
  const isBusy = loading !== null;

  const refreshRequirementData = useCallback(async (id: string, includeSearch = false) => {
    const tasks: Promise<void>[] = [
      candidatePoolApi.getShortlist(id).then((result) => setShortlist(result.shortlist)),
      candidatePoolApi.getPipeline(id).then((result) => setPipeline(result.candidates)),
    ];
    if (includeSearch) tasks.push(candidatePoolApi.search(id).then((result) => setResults(result.ranked_candidates)));
    await Promise.all(tasks);
  }, []);

  useEffect(() => {
    const id = params.get("requirement");
    if (!id || !hasAccess) return;
    setRequirementId(id);
    setLoading("load");
    refreshRequirementData(id, true).catch((cause) => setError(errorMessage(cause))).finally(() => setLoading(null));
  }, [hasAccess, params, refreshRequirementData]);

  const submitRequirement = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null); setNotice(null); setLoading("requirement");
    try {
      const created = await candidatePoolApi.createRequirement({
        ...requirement,
        job_role: requirement.job_role?.trim() || undefined,
        required_skills: (requirement.required_skills || []).filter(Boolean),
        location: requirement.location?.trim() || undefined,
        education: requirement.education?.trim() || undefined,
      });
      setRequirementId(created.requirement_id);
      router.replace(`/candidates?requirement=${encodeURIComponent(created.requirement_id)}`);
      setNotice("Hiring requirement saved. Searching the persistent candidate pool.");
      const result = await candidatePoolApi.search(created.requirement_id);
      setResults(result.ranked_candidates);
      await refreshRequirementData(created.requirement_id);
    } catch (cause) { setError(errorMessage(cause)); }
    finally { setLoading(null); }
  };

  const search = async () => {
    if (!requirementId) return;
    setError(null); setNotice(null); setLoading("search");
    try {
      const result = await candidatePoolApi.search(requirementId);
      setResults(result.ranked_candidates);
      await refreshRequirementData(requirementId);
      setNotice(result.ranked_candidates.length ? "Candidate search updated." : "No matching candidates found.");
    } catch (cause) { setError(errorMessage(cause)); }
    finally { setLoading(null); }
  };

  const importExistingResumes = async () => {
    setError(null); setNotice(null); setLoading("import");
    try {
      const result = await candidatePoolApi.importExistingResumes();
      setImportSummary(result);
      if (requirementId) await search();
      setNotice("Existing resumes were processed from the approved upload location.");
    } catch (cause) { setError(errorMessage(cause)); }
    finally { setLoading(null); }
  };

  const shortlistCandidate = async (candidate: Candidate) => {
    if (!requirementId) return;
    setError(null); setLoading(`shortlist-${candidate.candidate_id}`);
    try {
      await candidatePoolApi.addShortlist(requirementId, candidate.candidate_id);
      setResults((items) => items.map((item) => item.candidate_id === candidate.candidate_id ? { ...item, shortlisted: true } : item));
      await refreshRequirementData(requirementId);
      setNotice("Candidate successfully shortlisted.");
    } catch (cause) { setError(errorMessage(cause)); }
    finally { setLoading(null); }
  };

  const removeShortlist = async (candidateId: string) => {
    if (!requirementId) return;
    setError(null); setLoading(`remove-${candidateId}`);
    try {
      await candidatePoolApi.removeShortlist(requirementId, candidateId);
      setResults((items) => items.map((item) => item.candidate_id === candidateId ? { ...item, shortlisted: false, recruitment_status: null } : item));
      await refreshRequirementData(requirementId);
      setNotice("Candidate removed from shortlist.");
    } catch (cause) { setError(errorMessage(cause)); }
    finally { setLoading(null); }
  };

  const loadProfile = async (candidateId: string) => {
    setError(null); setLoading(`profile-${candidateId}`);
    try { setProfile(await candidatePoolApi.getCandidate(candidateId)); }
    catch (cause) { setError(errorMessage(cause)); }
    finally { setLoading(null); }
  };

  const addToRecruitment = async (candidateId: string) => {
    if (!requirementId) return;
    setError(null); setLoading(`recruit-${candidateId}`);
    try {
      await candidatePoolApi.addRecruitment(requirementId, candidateId);
      await refreshRequirementData(requirementId);
      setNotice("Candidate added to the recruitment pipeline.");
    } catch (cause) { setError(errorMessage(cause)); }
    finally { setLoading(null); }
  };

  const transition = async (entry: RecruitmentEntry, action: "pending" | "complete" | "select" | "reject" | "withdraw") => {
    setError(null); setLoading(`transition-${entry.recruitment_id}`);
    try {
      if (action === "pending") await candidatePoolApi.moveInterviewPending(entry.recruitment_id);
      if (action === "complete") await candidatePoolApi.completeInterview(entry.recruitment_id, window.prompt("Optional interview note") || undefined);
      if (action === "select") await candidatePoolApi.selectCandidate(entry.recruitment_id, window.prompt("Optional decision note") || undefined);
      if (action === "reject") await candidatePoolApi.rejectCandidate(entry.recruitment_id, window.prompt("Optional decision note") || undefined);
      if (action === "withdraw") await candidatePoolApi.withdrawCandidate(entry.recruitment_id);
      if (requirementId) await refreshRequirementData(requirementId);
      setNotice("Recruitment status updated.");
    } catch (cause) { setError(errorMessage(cause)); }
    finally { setLoading(null); }
  };

  const schedule = async (entry: RecruitmentEntry) => {
    if (!requirementId || !scheduleAt) return;
    setError(null); setLoading(`schedule-${entry.recruitment_id}`);
    try {
      await candidatePoolApi.scheduleInterview(entry.recruitment_id, new Date(scheduleAt).toISOString());
      await refreshRequirementData(requirementId);
      setScheduleId(null); setScheduleAt(""); setNotice("Interview scheduled successfully.");
    } catch (cause) { setError(errorMessage(cause)); }
    finally { setLoading(null); }
  };

  const pipelineByStatus = useMemo(() => PIPELINE_STATUSES.reduce<Record<string, RecruitmentEntry[]>>((groups, status) => {
    groups[status] = pipeline.filter((item) => item.status === status); return groups;
  }, {}), [pipeline]);

  if (authLoading) return <div className="grid min-h-screen place-items-center text-slate-300">Loading workspace…</div>;
  if (!user) return <div className="grid min-h-screen place-items-center text-slate-300">Please sign in to access the candidate pool.</div>;
  if (!hasAccess) return <div className="grid min-h-screen place-items-center p-6 text-center text-slate-300">Your role does not have access to candidate-pool management.</div>;

  return <AppShell><main className="mx-auto max-w-[1600px] space-y-7 p-5 md:p-8">
    <header className="flex flex-col justify-between gap-4 md:flex-row md:items-end">
      <div><p className="text-xs font-semibold uppercase tracking-[0.22em] text-primary-300">Persistent candidate pool</p>
        <h1 className="mt-2 text-3xl font-semibold text-white">Candidate search & recruitment</h1>
        <p className="mt-2 text-sm text-slate-400">Search saved candidate profiles, shortlist them, and manage the requirement-specific pipeline.</p></div>
      <div className="flex flex-wrap gap-2"><Button variant="outline" onClick={importExistingResumes} disabled={isBusy}>{loading === "import" ? <Loader2 className="animate-spin" /> : <FileUp />} Import existing resumes</Button>{requirementId && <Button variant="outline" onClick={search} disabled={isBusy}>{loading === "search" ? <Loader2 className="animate-spin" /> : <Users />} Refresh search</Button>}</div>
    </header>

    {error && <Notice kind="error" text={error} />}{notice && <Notice kind="success" text={notice} />}

    {importSummary && <Card><CardContent className="p-4"><p className="text-sm font-medium text-white">Import results</p><p className="mt-1 text-xs text-slate-400">Processed from the existing approved resume upload location. Resume contents are not displayed.</p><dl className="mt-3 grid grid-cols-2 gap-3 text-sm sm:grid-cols-3 lg:grid-cols-6"><ImportMetric label="Total files" value={importSummary.total_files} /><ImportMetric label="Processed" value={importSummary.processed} /><ImportMetric label="Created" value={importSummary.created} /><ImportMetric label="Updated" value={importSummary.updated} /><ImportMetric label="Duplicates" value={importSummary.duplicates} /><ImportMetric label="Failed" value={importSummary.failed} /></dl></CardContent></Card>}

    <Card><CardHeader><CardTitle className="flex items-center gap-2"><BriefcaseBusiness className="text-primary-300" /> Create a hiring requirement</CardTitle></CardHeader>
      <CardContent><form onSubmit={submitRequirement} className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <Field label="Job role"><Input required value={requirement.job_role || ""} onChange={(e) => setRequirement({ ...requirement, job_role: e.target.value })} placeholder="Python Developer" /></Field>
        <Field label="Job description"><textarea maxLength={10000} value={requirement.job_description || ""} onChange={(e) => setRequirement({ ...requirement, job_description: e.target.value })} placeholder="Describe the role and responsibilities" className="min-h-24 rounded-md border border-white/10 bg-slate-950 p-3 text-sm text-white" /></Field>
        <Field label="Required skills"><Input value={(requirement.required_skills || []).join(", ")} onChange={(e) => setRequirement({ ...requirement, required_skills: e.target.value.split(",").map((x) => x.trim()).filter(Boolean) })} placeholder="Python, FastAPI, SQL" /></Field>
        <Field label="Minimum experience (years)"><Input type="number" min="0" step="0.5" value={requirement.minimum_experience_years ?? ""} onChange={(e) => setRequirement({ ...requirement, minimum_experience_years: toNumber(e.target.value) })} /></Field>
        <Field label="Location"><Input value={requirement.location || ""} onChange={(e) => setRequirement({ ...requirement, location: e.target.value })} placeholder="Bangalore" /></Field>
        <Field label="Education"><Input value={requirement.education || ""} onChange={(e) => setRequirement({ ...requirement, education: e.target.value })} placeholder="BTech / BE / MCA" /></Field>
        <Field label="Minimum CGPA"><Input type="number" min="0" max="10" step="0.1" value={requirement.minimum_cgpa ?? ""} onChange={(e) => setRequirement({ ...requirement, minimum_cgpa: toNumber(e.target.value) })} /></Field>
        <Field label="Candidates required"><Input type="number" min="1" value={requirement.requested_count ?? ""} onChange={(e) => setRequirement({ ...requirement, requested_count: toNumber(e.target.value) })} /></Field>
        <label className="flex items-center gap-2 self-end pb-2 text-sm text-slate-300"><input type="checkbox" checked={Boolean(requirement.is_public)} onChange={(e) => setRequirement({ ...requirement, is_public: e.target.checked })} className="h-4 w-4 accent-cyan-400" /> Publish on public careers page</label>
        <div className="flex items-end"><Button className="w-full" type="submit" disabled={isBusy}>{loading === "requirement" && <Loader2 className="animate-spin" />} Save & search</Button></div>
      </form></CardContent></Card>

    <CandidateIntakePanel requirementId={requirementId} />

    {requirementId && <>
      <section><SectionTitle title="AI-ranked candidates" subtitle={results.length ? `${results.length} compatible persisted candidate profile${results.length === 1 ? "" : "s"}` : "Search results will appear here."} />
        {loading === "load" || loading === "search" ? <Loading text="Searching candidates…" /> : results.length === 0 ? <Empty text="No matching candidates found." /> : <div className="grid gap-4 xl:grid-cols-2">{results.map((candidate) => <CandidateCard key={candidate.candidate_id} candidate={candidate} busy={isBusy} onProfile={loadProfile} onShortlist={shortlistCandidate} onRemove={removeShortlist} />)}</div>}
      </section>
      <section><SectionTitle title="Shortlist" subtitle="Persistent shortlist for this hiring requirement." />
        {shortlist.length === 0 ? <Empty text="No candidates shortlisted yet." /> : <div className="grid gap-3 lg:grid-cols-2">{shortlist.map((entry) => <Card key={entry.shortlist_id}><CardContent className="flex items-center justify-between gap-3 p-4"><div><p className="font-medium text-white">{entry.candidate.name || "Unnamed candidate"}</p><p className="text-sm text-slate-400">{entry.candidate.skills.join(" · ") || "Skills not specified"}</p></div><div className="flex flex-wrap gap-2"><Button size="sm" variant="outline" onClick={() => loadProfile(entry.candidate_profile_id)}>View</Button><Button size="sm" onClick={() => addToRecruitment(entry.candidate_profile_id)} disabled={isBusy || Boolean(pipeline.find((item) => item.candidate_profile_id === entry.candidate_profile_id))}>Move to recruitment</Button><Button size="sm" variant="destructive" onClick={() => removeShortlist(entry.candidate_profile_id)} disabled={isBusy}>Remove</Button></div></CardContent></Card>)}</div>}
      </section>
      <InterviewWorkflowPanel requirementId={requirementId} shortlist={shortlist} initialInterviewId={params.get("interview") || undefined} />
      <section><SectionTitle title="Recruitment pipeline" subtitle="Status changes are validated by the backend." />
        {pipeline.length === 0 ? <Empty text="Move a shortlisted candidate into recruitment to begin the pipeline." /> : <div className="grid gap-4 md:grid-cols-2 2xl:grid-cols-4">{PIPELINE_STATUSES.map((status) => <PipelineColumn key={status} status={status} entries={pipelineByStatus[status]} busy={isBusy} scheduleId={scheduleId} scheduleAt={scheduleAt} setScheduleId={setScheduleId} setScheduleAt={setScheduleAt} onSchedule={schedule} onTransition={transition} onProfile={loadProfile} />)}</div>}
      </section>
    </>}
    {profile && <ProfileDialog candidate={profile} onClose={() => setProfile(null)} />}
  </main></AppShell>;
}

function Field({ label, children }: { label: string; children: ReactNode }) { return <label className="grid gap-1.5 text-sm text-slate-300"><span>{label}</span>{children}</label>; }
function Notice({ kind, text }: { kind: "error" | "success"; text: string }) { return <div className={`flex items-center gap-2 rounded-xl border p-3 text-sm ${kind === "error" ? "border-red-400/30 bg-red-500/10 text-red-200" : "border-emerald-400/30 bg-emerald-500/10 text-emerald-200"}`}>{kind === "error" ? <CircleAlert size={17} /> : <CheckCircle2 size={17} />}{text}</div>; }
function SectionTitle({ title, subtitle }: { title: string; subtitle: string }) { return <div className="mb-3"><h2 className="text-xl font-semibold text-white">{title}</h2><p className="text-sm text-slate-400">{subtitle}</p></div>; }
function Empty({ text }: { text: string }) { return <div className="rounded-2xl border border-dashed border-white/15 bg-slate-900/40 p-8 text-center text-sm text-slate-400">{text}</div>; }
function Loading({ text }: { text: string }) { return <div className="flex items-center gap-2 rounded-2xl border border-white/10 bg-slate-900/40 p-8 text-sm text-slate-300"><Loader2 className="animate-spin" />{text}</div>; }
function ImportMetric({ label, value }: { label: string; value: number }) { return <div className="rounded-lg bg-slate-950/50 p-3"><dt className="text-xs text-slate-500">{label}</dt><dd className="mt-1 font-semibold text-slate-100">{value}</dd></div>; }

function CandidateCard({ candidate, busy, onProfile, onShortlist, onRemove }: { candidate: Candidate; busy: boolean; onProfile: (id: string) => void; onShortlist: (candidate: Candidate) => void; onRemove: (id: string) => void }) {
  return <Card><CardContent className="space-y-4 p-5"><div className="flex justify-between gap-3"><div><h3 className="text-lg font-semibold text-white">{candidate.name || "Unnamed candidate"}</h3><p className="mt-1 text-sm text-slate-400">{candidate.education.join(" · ") || "Education not specified"}</p></div>{candidate.score != null && <Badge variant="success">Match score: {Math.round(candidate.score)}%</Badge>}</div>
    <div className="flex flex-wrap gap-2">{candidate.skills.map((skill) => <Badge key={skill} variant="outline">{skill}</Badge>)}</div>
    <dl className="grid gap-2 text-sm text-slate-300 sm:grid-cols-2"><div><dt className="text-slate-500">Experience</dt><dd>{experienceText(candidate.experience)}</dd></div><div><dt className="text-slate-500">Location</dt><dd>{candidate.location || "Not specified"}</dd></div><div><dt className="text-slate-500">CGPA</dt><dd>{candidate.cgpa ?? "Not specified"}</dd></div><div><dt className="text-slate-500">Source</dt><dd>{candidate.source || "Not specified"}</dd></div></dl>
    {candidate.explanation && <p className="rounded-xl border border-primary/20 bg-primary/5 p-3 text-sm text-slate-300"><span className="font-medium text-primary-200">Why this candidate: </span>{candidate.explanation}</p>}
    <div className="flex flex-wrap gap-2"><Button size="sm" variant="outline" onClick={() => onProfile(candidate.candidate_id)} disabled={busy}>View profile</Button>{candidate.shortlisted ? <><Badge variant="success">Shortlisted</Badge>{candidate.recruitment_status && <Badge variant="secondary">{candidate.recruitment_status.replace(/_/g, " ")}</Badge>}<Button size="sm" variant="destructive" onClick={() => onRemove(candidate.candidate_id)} disabled={busy}>Remove shortlist</Button></> : <Button size="sm" onClick={() => onShortlist(candidate)} disabled={busy}>Shortlist <ChevronRight /></Button>}</div>
  </CardContent></Card>;
}

function PipelineColumn({ status, entries, busy, scheduleId, scheduleAt, setScheduleId, setScheduleAt, onSchedule, onTransition, onProfile }: { status: RecruitmentStatus; entries: RecruitmentEntry[]; busy: boolean; scheduleId: string | null; scheduleAt: string; setScheduleId: (id: string | null) => void; setScheduleAt: (value: string) => void; onSchedule: (entry: RecruitmentEntry) => void; onTransition: (entry: RecruitmentEntry, action: "pending" | "complete" | "select" | "reject" | "withdraw") => void; onProfile: (id: string) => void }) {
  return <Card className="min-h-40"><CardHeader className="p-4"><CardTitle className="flex justify-between text-sm uppercase tracking-wide"><span>{status.replace(/_/g, " ")}</span><Badge variant="outline">{entries.length}</Badge></CardTitle></CardHeader><CardContent className="space-y-3 p-4 pt-0">{entries.map((entry) => <div key={entry.recruitment_id} className="space-y-2 rounded-xl border border-white/10 bg-slate-950/40 p-3"><p className="font-medium text-white">{entry.candidate.name || "Unnamed candidate"}</p><p className="text-xs text-slate-400">{entry.candidate.source || "Source not specified"}</p><div className="flex flex-wrap gap-2"><Button size="sm" variant="outline" onClick={() => onProfile(entry.candidate_profile_id)} disabled={busy}>View</Button>{status === "shortlisted" && <Button size="sm" onClick={() => onTransition(entry, "pending")} disabled={busy}>Interview pending</Button>}{status === "interview_pending" && <Button size="sm" onClick={() => setScheduleId(scheduleId === entry.recruitment_id ? null : entry.recruitment_id)} disabled={busy}>Schedule</Button>}{status === "interview_scheduled" && <Button size="sm" onClick={() => onTransition(entry, "complete")} disabled={busy}>Complete</Button>}{status === "interviewed" && <><Button size="sm" onClick={() => onTransition(entry, "select")} disabled={busy}>Select</Button><Button size="sm" variant="destructive" onClick={() => onTransition(entry, "reject")} disabled={busy}>Reject</Button></>}{["shortlisted", "interview_pending", "interview_scheduled", "interviewed"].includes(status) && <Button size="sm" variant="ghost" onClick={() => onTransition(entry, "withdraw")} disabled={busy}>Withdraw</Button>}</div>{scheduleId === entry.recruitment_id && <form className="flex gap-2" onSubmit={(event) => { event.preventDefault(); onSchedule(entry); }}><Input required type="datetime-local" value={scheduleAt} onChange={(event) => setScheduleAt(event.target.value)} /><Button size="sm" type="submit" disabled={busy}>Save</Button></form>}{entry.scheduled_at && <p className="text-xs text-slate-400">Scheduled: {new Date(entry.scheduled_at).toLocaleString()}</p>}</div>)}</CardContent></Card>;
}

function ProfileDialog({ candidate, onClose }: { candidate: Candidate; onClose: () => void }) { return <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/80 p-4" role="dialog" aria-modal="true"><Card className="max-h-[90vh] w-full max-w-2xl overflow-y-auto"><CardHeader className="flex-row items-start justify-between"><div><CardTitle>{candidate.name || "Candidate profile"}</CardTitle><p className="mt-1 text-sm text-slate-400">{candidate.source || "Source not specified"}</p></div><Button size="sm" variant="ghost" onClick={onClose}>Close</Button></CardHeader><CardContent className="space-y-4"><ProfileItem label="Email" value={candidate.email} /><ProfileItem label="Phone" value={candidate.phone} /><ProfileItem label="Skills" value={candidate.skills.join(" · ")} /><ProfileItem label="Education" value={candidate.education.join(" · ")} /><ProfileItem label="Projects" value={(candidate.projects || []).join(" · ")} /><ProfileItem label="Experience" value={experienceText(candidate.experience)} /><ProfileItem label="CGPA" value={candidate.cgpa?.toString()} /><ProfileItem label="Location" value={candidate.location} /><ProfileItem label="Profile status" value={candidate.profile_status} /></CardContent></Card></div>; }
function ProfileItem({ label, value }: { label: string; value?: string | null }) { return <div><p className="text-xs uppercase tracking-wide text-slate-500">{label}</p><p className="mt-1 text-sm text-slate-200">{value || "Not specified"}</p></div>; }
