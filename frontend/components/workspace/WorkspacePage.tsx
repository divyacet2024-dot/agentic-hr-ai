"use client";

import { useCallback, useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import Link from "next/link";
import { ArrowDownToLine, Search, RefreshCw, Sparkles, UploadCloud, X } from "lucide-react";
import AppShell from "@/components/layout/AppShell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { candidatePoolApi, careersApi, type CandidateApplication, type EvaluationDecision, type HiringRequirement } from "@/services/CandidatePoolAPI";
import { downloadCsv, workspaceRequest } from "@/services/WorkspaceAPI";
import { useAuth } from "@/contexts/AuthContext";

type PageKind = "jobs" | "job" | "talent" | "shortlisted" | "waiting" | "interviews" | "interview" | "approvals" | "meetings" | "knowledge" | "integrations" | "profile" | "settings";
type RecordItem = Record<string, unknown>;
type PageProps = { kind: PageKind; id?: string };
const card = "rounded-2xl border border-white/10 bg-slate-900/70 p-5";
const muted = "text-sm text-slate-400";
const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

function toRows(input: unknown): RecordItem[] {
  if (Array.isArray(input)) return input.filter((item): item is RecordItem => Boolean(item) && typeof item === "object");
  if (input && typeof input === "object") {
    const arr = Object.values(input as Record<string, unknown>).find(Array.isArray);
    return Array.isArray(arr) ? arr.filter((item): item is RecordItem => Boolean(item) && typeof item === "object") : [];
  }
  return [];
}
function getString(row: RecordItem, keys: string[], fallback = "—"): string {
  for (const key of keys) if (typeof row[key] === "string" && row[key]) return row[key] as string;
  return fallback;
}
function getNumber(row: RecordItem, keys: string[]): number | null {
  for (const key of keys) if (typeof row[key] === "number") return row[key] as number;
  return null;
}
function StateNotice({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "error" }) {
  return <div role={tone === "error" ? "alert" : "status"} className={`${card} ${tone === "error" ? "border-rose-400/30 text-rose-200" : "text-slate-400"}`}>{children}</div>;
}
function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="block space-y-1.5"><span className="text-sm text-slate-300">{label}</span>{children}</label>;
}
function Badge({ children }: { children: ReactNode }) {
  return <span className="inline-flex rounded-full border border-indigo-300/20 bg-indigo-400/10 px-2.5 py-1 text-xs capitalize text-indigo-200">{children}</span>;
}

export default function WorkspacePage({ kind, id }: PageProps) {
  const { user, isLoading: authLoading } = useAuth();
  const [queryString, setQueryString] = useState("");
  useEffect(() => { setQueryString(window.location.search); }, []);
  const [requirements, setRequirements] = useState<HiringRequirement[]>([]);
  const [rows, setRows] = useState<RecordItem[]>([]);
  const [applications, setApplications] = useState<CandidateApplication[]>([]);
  const [selectedRequirement, setSelectedRequirement] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState("");
  const [search, setSearch] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [uploadFiles, setUploadFiles] = useState<File[]>([]);
  const [jobForm, setJobForm] = useState({ job_role: "", job_description: "", location: "", skills: "", requested_count: "" });
  const [knowledgeBases, setKnowledgeBases] = useState<RecordItem[]>([]);
  const [knowledgeBase, setKnowledgeBase] = useState("");
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [connectors, setConnectors] = useState<RecordItem[]>([]);
  const [applicantConnectors, setApplicantConnectors] = useState<RecordItem[]>([]);
  const [importSource, setImportSource] = useState("linkedin");
  const [importFile, setImportFile] = useState<File | null>(null);
  const [importMapping, setImportMapping] = useState("");
  const [intakeKey, setIntakeKey] = useState("");
  const [keyBusy, setKeyBusy] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [decision, setDecision] = useState<RecordItem | null>(null);
  const titles: Record<PageKind, string> = { jobs: "Jobs", job: "Job overview", talent: "Talent pool", shortlisted: "Shortlisted candidates", waiting: "Waiting list", interviews: "Interviews", interview: "Interview details", approvals: "Approvals", meetings: "Meetings", knowledge: "Knowledge base", integrations: "Integrations", profile: "Your profile", settings: "Settings" };
  const title = titles[kind];

  const load = useCallback(async () => {
    if (authLoading) return;
    if (!user) {
      setError("Sign in to view this page.");
      setLoading(false);
      return;
    }
    setLoading(true); setError("");
    try {
      if (kind === "jobs") {
        const [saved, publicJobs] = await Promise.all([candidatePoolApi.listRequirements(), careersApi.listOpenJobs()]);
        setRows([...saved.map((item) => ({ ...item, title: item.job_role, job_id: item.requirement_id, source: "Hiring requirement" })), ...publicJobs.map((item) => ({ ...item, source: "Careers listing" }))]);
      } else if (kind === "job") {
        try { const item = await candidatePoolApi.getRequirement(id || ""); setRows([{ ...item, source: "Hiring requirement" } as unknown as RecordItem]); setSelectedRequirement(item.requirement_id); }
        catch { const jobs = await careersApi.listOpenJobs(); const item = jobs.find((job) => job.job_id === id); if (!item) throw new Error("This job was not found in the hiring requirements or hosted careers listings."); setRows([{ ...item, source: "Careers listing" } as unknown as RecordItem]); }
      } else if (["talent", "shortlisted", "waiting"].includes(kind)) {
        const [reqs, apps] = await Promise.all([candidatePoolApi.listRequirements(), candidatePoolApi.listApplications()]); setRequirements(reqs); setApplications(apps);
        const requirementId = selectedRequirement || reqs[0]?.requirement_id || ""; if (!selectedRequirement) setSelectedRequirement(requirementId);
        if (kind === "talent") { if (!requirementId) setRows([]); else { const result = await candidatePoolApi.screenApplicants(requirementId); setRows(result.ranked_candidates as unknown as RecordItem[]); } }
        else if (kind === "shortlisted") { if (!requirementId) setRows([]); else { const result = await candidatePoolApi.getShortlist(requirementId); setRows(result.shortlist as unknown as RecordItem[]); } }
        else if (!requirementId) setRows([]);
        else { const pipeline = await candidatePoolApi.getPipeline(requirementId, "waiting_list"); setRows(pipeline.candidates as unknown as RecordItem[]); }
      } else if (kind === "interviews") {
        const reqs = await candidatePoolApi.listRequirements(); setRequirements(reqs);
        const list = await Promise.all(reqs.map(async (req) => { try { return (await candidatePoolApi.getInterviews(req.requirement_id)).interviews.map((item) => ({ ...item, requirement_id: req.requirement_id })); } catch { return []; } })); setRows(list.flat() as unknown as RecordItem[]);
      } else if (kind === "interview") setRows([await candidatePoolApi.getInterview(id || "") as unknown as RecordItem]);
      else if (kind === "approvals") setRows(toRows(await workspaceRequest<unknown>("/api/dashboard/approvals")));
      else if (kind === "meetings") setRows(toRows(await workspaceRequest<unknown>("/api/dashboard/calendar")));
      else if (kind === "knowledge") {
        const bases = toRows(await workspaceRequest<unknown>("/api/knowledge/bases")); setKnowledgeBases(bases);
        const slug = bases[0] ? getString(bases[0], ["slug", "name", "knowledge_base", "id"], "") : ""; if (!knowledgeBase && slug) setKnowledgeBase(slug);
        if (knowledgeBase || slug) setRows(toRows(await workspaceRequest<unknown>(`/api/knowledge/documents?knowledge_base=${encodeURIComponent(knowledgeBase || slug)}`)));
      } else if (kind === "integrations") {
        const [list, health, keys, applicantSources] = await Promise.all([workspaceRequest<unknown>("/api/integrations/connectors"), workspaceRequest<unknown>("/api/integrations/health"), workspaceRequest<{ keys: RecordItem[] }>("/api/intake/api-keys"), workspaceRequest<{ connectors: RecordItem[] }>("/api/applicants/connectors")]); setConnectors(toRows(list)); setRows(toRows(health)); setApplicantConnectors(applicantSources.connectors || []); setIntakeKey(keys.keys[0] ? getString(keys.keys[0], ["key_prefix"], "Active key exists; rotate to reveal a new key.") : "");
      } else if (kind === "profile") {
        const data = await workspaceRequest<RecordItem>("/api/auth/me"); setRows([data.user && typeof data.user === "object" ? data.user as RecordItem : data]);
      } else if (kind === "settings") setRows(user ? [{ name: user.name, email: user.email, role: user.role }] : []);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "The page could not load data from the backend."); }
    finally { setLoading(false); }
  }, [kind, id, selectedRequirement, knowledgeBase, user, authLoading]);

  useEffect(() => { void load(); }, [load]);
  const filteredRows = useMemo(() => rows.filter((row) => {
    const text = Object.values(row).flatMap((value) => typeof value === "string" || typeof value === "number" ? [String(value)] : []).join(" ").toLowerCase();
    return text.includes(search.toLowerCase()) && (!filter || text.includes(filter.toLowerCase()));
  }), [rows, search, filter]);

  async function createJob(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError(""); setNotice("");
    try { const item = await candidatePoolApi.createRequirement({ job_role: jobForm.job_role, job_description: jobForm.job_description, location: jobForm.location, required_skills: jobForm.skills.split(",").map((skill) => skill.trim()).filter(Boolean), requested_count: jobForm.requested_count ? Number(jobForm.requested_count) : undefined }); setNotice(`Job requirement created (${item.requirement_id}).`); setJobForm({ job_role: "", job_description: "", location: "", skills: "", requested_count: "" }); await load(); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to create job."); } finally { setBusy(false); }
  }
  async function uploadResumes() {
    if (!uploadFiles.length) return; setBusy(true); setError(""); setNotice(""); setUploadProgress(0);
    try { const result = await candidatePoolApi.bulkUpload(uploadFiles, selectedRequirement || undefined, setUploadProgress); setUploadProgress(100); setNotice(`Intake submitted: ${result.queued} parsed/queued, ${result.duplicates} duplicates, ${result.failed} failed. Processing continues asynchronously.`); setUploadFiles([]); await load(); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Resume upload failed."); } finally { setBusy(false); window.setTimeout(() => setUploadProgress(0), 900); }
  }
  async function toggleDemoConnector(connector: RecordItem) {
    const source = getString(connector, ["source"], "");
    if (!source) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await workspaceRequest(`/api/applicants/connectors/${encodeURIComponent(source)}`, {
        method: "PUT", body: JSON.stringify({ enabled: !Boolean(connector.enabled) }),
      });
      const data = await workspaceRequest<{ connectors: RecordItem[] }>("/api/applicants/connectors");
      setApplicantConnectors(data.connectors || []);
      setNotice(Boolean(connector.enabled) ? "Demo data connector disabled." : "Demo data connector enabled. Its records are clearly flagged as demo data.");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not update demo connector."); }
    finally { setBusy(false); }
  }
  async function importApplicantExport() {
    if (!importFile) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const form = new FormData();
      form.set("source", importSource);
      form.set("file", importFile);
      if (importMapping.trim()) form.set("mapping", importMapping);
      const result = await workspaceRequest<RecordItem>("/api/applicants/import", { method: "POST", body: form });
      setNotice(`Import complete: ${getNumber(result, ["created"]) ?? 0} added, ${getNumber(result, ["duplicates"]) ?? 0} duplicates, ${getNumber(result, ["failed"]) ?? 0} failed.`);
      setImportFile(null);
      const data = await workspaceRequest<{ connectors: RecordItem[] }>("/api/applicants/connectors");
      setApplicantConnectors(data.connectors || []);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Applicant export import failed."); }
    finally { setBusy(false); }
  }
  async function generateIntakeKey() {
    setKeyBusy(true); setError(""); setNotice("");
    try { const result = await workspaceRequest<{ key: { api_key: string } }>("/api/intake/api-keys", { method: "POST" }); setIntakeKey(result.key.api_key); setNotice("A new intake API key was generated. Copy it now; the secret is only shown once."); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Could not generate an intake API key."); }
    finally { setKeyBusy(false); }
  }
  async function addToShortlist(candidate: RecordItem) {
    const candidateId = getString(candidate, ["candidate_id", "candidate_profile_id", "profile_id"], ""); if (!candidateId || !selectedRequirement) return;
    setBusy(true); try { await candidatePoolApi.addShortlist(selectedRequirement, candidateId); setNotice("Candidate added to shortlist."); await load(); } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not update shortlist."); } finally { setBusy(false); }
  }
  function explainCandidate(candidate: RecordItem) {
    setDecision({ title: getString(candidate, ["name", "candidate_name"], "Candidate"), reasoning: getString(candidate, ["explanation", "remarks"], "The backend has not provided an explanation for this candidate."), recommendation: getString(candidate, ["recommendation", "recruitment_status", "status"], "No recommendation supplied") });
  }
  async function submitKnowledge(event: FormEvent) { event.preventDefault(); if (!question.trim() || !knowledgeBase) return; setBusy(true); setError(""); try { const result = await workspaceRequest<RecordItem>("/api/knowledge/query", { method: "POST", body: JSON.stringify({ knowledge_base: knowledgeBase, question: question.trim() }) }); setAnswer(JSON.stringify(result, null, 2)); } catch (cause) { setError(cause instanceof Error ? cause.message : "Knowledge query failed."); } finally { setBusy(false); } }
  async function decideInterview(interviewId: string, value: EvaluationDecision) {
    if (!interviewId || interviewId === "—") {
      setError("The interview record does not include an ID for this decision.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await candidatePoolApi.decideInterviewEvaluation(interviewId, value);
      setNotice(value === "another_round"
        ? "Candidate marked for another round. Schedule the next interview separately."
        : `Human review decision submitted: ${value}.`);
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Decision could not be submitted.");
    } finally {
      setBusy(false);
    }
  }

  const renderCandidate = (row: RecordItem, index: number) => {
    const candidate = (row.candidate && typeof row.candidate === "object" ? row.candidate : row) as RecordItem;
    const candidateId = getString(candidate, ["candidate_id", "candidate_profile_id", "profile_id"], "");
    const name = getString(candidate, ["name", "candidate_name", "applicant_name"], "Candidate");
    const score = getNumber(candidate, ["score", "match_score", "final_match_score"]);
    return <article key={candidateId || String(row.shortlist_id || row.interview_id || index)} className={card}><div className="flex flex-wrap items-start justify-between gap-3"><div><h3 className="font-semibold text-white">{name}</h3><p className={muted}>{getString(candidate, ["email", "applicant_email"], "Contact not provided")}</p></div><Badge>{getString(row, ["status", "recruitment_status"], getString(candidate, ["recruitment_status", "profile_status"], "In review"))}</Badge></div><div className="mt-4 grid grid-cols-2 gap-3"><div><p className="text-xs text-slate-500">Match score</p><p className="text-lg font-semibold text-white">{score == null ? "—" : `${score}%`}</p></div><div><p className="text-xs text-slate-500">Interview score</p><p className="text-lg font-semibold text-white">{getNumber(row, ["interview_score", "score"]) ?? "—"}</p></div></div><p className="mt-3 line-clamp-3 text-sm text-slate-300">{getString(candidate, ["explanation", "remarks"], "No AI explanation has been supplied by the backend.")}</p><div className="mt-4 flex flex-wrap gap-2"><Button variant="outline" onClick={() => explainCandidate(candidate)}>Explain</Button>{kind === "talent" && candidateId && <Button onClick={() => void addToShortlist(candidate)} disabled={busy}>Shortlist</Button>}</div></article>;
  };

  const renderInterview = (row: RecordItem, index: number) => {
    const report = row.report && typeof row.report === "object" && !Array.isArray(row.report)
      ? row.report as RecordItem
      : {};
    const scoreData = report.scores && typeof report.scores === "object" && !Array.isArray(report.scores)
      ? Object.entries(report.scores as Record<string, unknown>)
      : [];
    const inconsistencies = Array.isArray(report.inconsistencies)
      ? report.inconsistencies.filter((item): item is RecordItem => Boolean(item) && typeof item === "object")
      : [];
    const interviewId = getString(row, ["interview_id"], "");
    const hrDecision = getString(row, ["hr_decision"], "pending");
    const canDecide = row.status === "completed" && hrDecision === "pending";
    return <article key={interviewId || index} className={`${card} space-y-4`}>
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-semibold text-white">{getString(row, ["candidate_name", "name"], "Candidate")}</h2>
          <p className={`${muted} mt-1`}>{getString(row, ["job_title", "requirement_id"], "Job unavailable")}</p>
        </div>
        <Badge>{getString(row, ["status"], "Status unavailable")}</Badge>
      </header>
      <section>
        <h3 className="text-sm font-semibold text-white">Rubric scores</h3>
        {scoreData.length > 0 ? <div className="mt-2 space-y-3">{scoreData.map(([category, value]) => {
          const score = value && typeof value === "object" && !Array.isArray(value) ? value as RecordItem : {};
          return <div key={category} className="rounded-xl bg-slate-950/60 p-3">
            <p className="font-medium capitalize text-slate-200">{category.replace(/_/g, " ")} · {getNumber(score, ["score"]) ?? "—"}/10</p>
            <blockquote className="mt-2 border-l-2 border-indigo-400/50 pl-3 text-sm text-slate-400">
              “{getString(score, ["evidence_quote"], "No quoted evidence was provided.")}”
            </blockquote>
          </div>;
        })}</div> : <p className={`${muted} mt-2`}>No rubric scores or quoted evidence were returned.</p>}
      </section>
      <section>
        <h3 className="text-sm font-semibold text-white">Resume-vs-answer inconsistencies</h3>
        {inconsistencies.length > 0
          ? <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-300">{inconsistencies.map((item, inconsistencyIndex) => <li key={`${getString(item, ["claim"], "claim")}-${inconsistencyIndex}`}><strong>{getString(item, ["claim"], "Claim")}:</strong> {getString(item, ["issue"], "Review the resume claim against the interview answer.")}{item.severity ? ` (${String(item.severity)} severity)` : ""}</li>)}</ul>
          : <p className={`${muted} mt-2`}>No resume-vs-answer inconsistencies identified.</p>}
      </section>
      <section>
        <h3 className="text-sm font-semibold text-white">Summary</h3>
        <p className="mt-2 text-sm text-slate-300">{getString(report, ["summary", "executive_summary"], "No evaluation summary was returned.")}</p>
      </section>
      <section className="rounded-xl border border-amber-300/20 bg-amber-300/5 p-3">
        <h3 className="text-sm font-semibold text-amber-100">{hrDecision === "pending" ? "AI recommendation, pending human review" : "AI recommendation"}</h3>
        <p className="mt-1 text-sm text-amber-50">{getString(report, ["recommendation"], "No AI recommendation was returned.")}</p>
        <p className="mt-2 text-xs text-amber-100/70">{hrDecision === "pending" ? "A human must make the decision." : `Human decision recorded: ${hrDecision.replace(/_/g, " ")}.`}</p>
      </section>
      <div className="flex flex-wrap gap-2">
        <Button disabled={!canDecide || busy} onClick={() => void decideInterview(interviewId, "approve")}>Approve</Button>
        <Button variant="outline" disabled={!canDecide || busy} onClick={() => void decideInterview(interviewId, "reject")}>Reject</Button>
        <Button variant="outline" disabled={!canDecide || busy} onClick={() => void decideInterview(interviewId, "another_round")}>Another round</Button>
        {kind === "interviews" && interviewId && <Link href={`/interviews/${encodeURIComponent(interviewId)}`} className="inline-flex items-center rounded-lg border border-white/10 px-3 py-2 text-sm text-indigo-200 hover:text-white">View details</Link>}
      </div>
    </article>;
  };

  const isCandidatePage = ["talent", "shortlisted", "waiting", "interviews"].includes(kind);
  const jobWizardOpen = kind === "jobs" && new URLSearchParams(queryString).get("new") === "1";
  const onDrop = (event: React.DragEvent<HTMLDivElement>) => { event.preventDefault(); setUploadFiles(Array.from(event.dataTransfer.files)); };
  return <AppShell><main className="mx-auto max-w-[1500px] space-y-6 p-4 sm:p-6 lg:p-8">
    <header className="flex flex-wrap items-end justify-between gap-4"><div><p className="text-xs font-semibold uppercase tracking-[0.2em] text-indigo-300">RecruitAI workspace</p><h1 className="mt-2 text-3xl font-semibold text-white">{title}</h1><p className="mt-2 max-w-2xl text-sm text-slate-400">Connected to your hiring workspace. Results shown here come from configured backend services.</p></div><div className="flex flex-wrap gap-2"><Button variant="outline" onClick={() => void load()}><RefreshCw className="mr-2 h-4 w-4" /> Refresh</Button>{rows.length > 0 && <Button variant="outline" onClick={() => void downloadCsv(`${kind}.csv`, filteredRows)}><ArrowDownToLine className="mr-2 h-4 w-4" /> Export CSV</Button>}</div></header>
    {notice && <StateNotice>{notice}</StateNotice>}{error && <StateNotice tone="error">{error}</StateNotice>}
    {kind === "jobs" && <section className={card}><h2 className="font-semibold text-white">Create a hiring requirement</h2><p className={`${muted} mt-1`}>Save role requirements to power candidate screening.</p><form onSubmit={(event)=>void createJob(event)} className="mt-4 grid gap-4 md:grid-cols-2"><Field label="Job title"><Input required value={jobForm.job_role} onChange={(event)=>setJobForm({...jobForm,job_role:event.target.value})} placeholder="e.g. Product Designer" /></Field><Field label="Location"><Input value={jobForm.location} onChange={(event)=>setJobForm({...jobForm,location:event.target.value})} placeholder="City or remote" /></Field><Field label="Required skills (comma separated)"><Input value={jobForm.skills} onChange={(event)=>setJobForm({...jobForm,skills:event.target.value})} placeholder="Research, Figma, prototyping" /></Field><Field label="Headcount"><Input type="number" min="1" value={jobForm.requested_count} onChange={(event)=>setJobForm({...jobForm,requested_count:event.target.value})} placeholder="Optional" /></Field><div className="md:col-span-2"><Field label="Job description"><textarea required value={jobForm.job_description} onChange={(event)=>setJobForm({...jobForm,job_description:event.target.value})} rows={3} className="w-full rounded-xl border border-white/10 bg-slate-950/60 p-3 text-sm text-white" /></Field></div><div className="md:col-span-2"><Button disabled={busy}>{busy ? "Saving…" : "Create job"}</Button></div></form>{jobWizardOpen && <p className="mt-3 text-sm text-indigo-200">New job wizard opened. Complete the requirements above to save.</p>}</section>}
    {kind === "job" && !loading && !error && rows[0] && <section className={card}><h2 className="text-xl font-semibold text-white">{getString(rows[0], ["job_role", "title", "name"])}</h2><p className="mt-2 text-slate-300">{getString(rows[0], ["job_description", "description"], "No description provided.")}</p><p className={`${muted} mt-2`}>Location: {getString(rows[0], ["location"])}</p><div className="mt-4 flex gap-2"><Link href={`/talent-pool?requirement=${encodeURIComponent(id || "")}`} className="rounded-lg bg-indigo-500 px-3 py-2 text-sm text-white">Screen candidates</Link><Link href={`/interviews?requirement=${encodeURIComponent(id || "")}`} className="rounded-lg border border-white/10 px-3 py-2 text-sm text-slate-200">Interviews</Link></div></section>}
    {isCandidatePage && <div className="grid gap-3 sm:grid-cols-2"><Field label="Search"><div className="relative"><Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" /><Input className="pl-9" value={search} onChange={(event)=>setSearch(event.target.value)} placeholder="Search name, skill, email…" /></div></Field>{requirements.length > 0 && <Field label="Job requirement"><select value={selectedRequirement} onChange={(event)=>setSelectedRequirement(event.target.value)} className="h-10 w-full rounded-xl border border-white/10 bg-slate-950 px-3 text-sm text-white">{requirements.map((req)=><option key={req.requirement_id} value={req.requirement_id}>{req.job_role || req.requirement_id}</option>)}</select></Field>}<Field label="Filter by text"><Input value={filter} onChange={(event)=>setFilter(event.target.value)} placeholder="Status, skill, or recommendation" /></Field></div>}
    {kind === "talent" && <section className={card}><div className="flex flex-wrap items-start justify-between gap-3"><div><h2 className="font-semibold text-white">Bulk resume intake</h2><p className={`${muted} mt-1`}>Select or drop multiple PDF/DOCX resumes. ZIP support depends on the backend upload contract.</p></div><Sparkles className="h-5 w-5 text-indigo-300" /></div><div onDragOver={(event)=>event.preventDefault()} onDrop={onDrop} className="mt-4 rounded-2xl border border-dashed border-indigo-300/30 bg-slate-950/30 p-6 text-center"><UploadCloud className="mx-auto h-8 w-8 text-indigo-300" /><p className="mt-2 text-sm text-slate-200">Drop resumes here or choose files</p><input aria-label="Choose resume files" type="file" multiple accept=".pdf,.docx,.zip" onChange={(event)=>setUploadFiles(Array.from(event.target.files || []))} className="mx-auto mt-3 block max-w-full text-xs text-slate-400 file:mr-3 file:rounded-lg file:border-0 file:bg-indigo-500 file:px-3 file:py-2 file:text-white" />{uploadFiles.length > 0 && <p className="mt-3 text-sm text-slate-300">{uploadFiles.length} file(s) selected: {uploadFiles.map((file)=>file.name).join(", ")}</p>}</div>{uploadProgress > 0 && <div className="mt-3 h-2 overflow-hidden rounded-full bg-white/10"><div className="h-full bg-indigo-400 transition-all" style={{width:`${uploadProgress}%`}} /></div>}<div className="mt-3 flex flex-wrap items-center gap-2"><Button disabled={!uploadFiles.length || busy} onClick={()=>void uploadResumes()}>{busy ? "Uploading…" : "Upload and process"}</Button><span className="text-xs text-slate-500">Parsing status may update asynchronously in the backend.</span></div></section>}
    {kind === "knowledge" && <form onSubmit={(event)=>void submitKnowledge(event)} className={`${card} space-y-3`}><h2 className="font-semibold text-white">Ask your knowledge base</h2><Field label="Knowledge base"><select value={knowledgeBase} onChange={(event)=>setKnowledgeBase(event.target.value)} className="h-10 w-full rounded-xl border border-white/10 bg-slate-950 px-3 text-sm text-white">{knowledgeBases.map((base,index)=>{const slug=getString(base,["slug","name","knowledge_base","id"],`base-${index}`);return <option key={slug} value={slug}>{slug}</option>;})}</select></Field><Field label="Question"><Input value={question} onChange={(event)=>setQuestion(event.target.value)} placeholder="Ask a policy or process question" /></Field><Button disabled={busy || !knowledgeBase || !question.trim()}>{busy ? "Searching…" : "Search knowledge"}</Button>{answer && <pre className="max-h-80 overflow-auto whitespace-pre-wrap rounded-xl bg-slate-950 p-4 text-xs text-slate-300">{answer}</pre>}<h3 className="pt-2 font-medium text-white">Indexed documents</h3>{rows.length === 0 && !loading && <p className={muted}>No indexed documents were returned.</p>}</form>}
    {kind === "integrations" && <><section className={card}><h2 className="font-semibold text-white">Applicant sources</h2><p className={`${muted} mt-1`}>Use official integrations, careers mailbox alerts, or authorized exports. No LinkedIn, Naukri, or portal scraping is performed.</p><div className="mt-4 grid gap-3 md:grid-cols-2">{applicantConnectors.map((connector) => <article key={getString(connector, ["source"])} className="rounded-xl border border-white/10 bg-slate-950/40 p-4"><div className="flex items-start justify-between gap-3"><div><h3 className="font-medium text-white">{Boolean(connector.demo) ? "Demo data" : getString(connector, ["label", "source"])}</h3><p className="mt-1 text-xs capitalize text-indigo-200">{getString(connector, ["status"]).replace(/_/g, " ")}</p></div>{Boolean(connector.demo) && <Badge>Demo data</Badge>}</div><p className="mt-2 text-sm text-slate-400">{getString(connector, ["setup_instructions"], "Set up this source in the backend.")}</p><p className="mt-2 text-xs text-slate-500">Last sync: {typeof connector.last_sync_at === "string" ? new Date(connector.last_sync_at).toLocaleString() : "Never"}</p>{Boolean(connector.demo) && <Button className="mt-3" variant="outline" disabled={busy} onClick={()=>void toggleDemoConnector(connector)}>{Boolean(connector.enabled) ? "Disable demo data" : "Enable demo data"}</Button>}</article>)}</div></section><section className={card}><h2 className="font-semibold text-white">Import authorized applicant export</h2><p className={`${muted} mt-1`}>Upload CSV/XLSX supplied by LinkedIn or AICTE and map source column names to standard fields.</p><div className="mt-4 grid gap-4 md:grid-cols-2"><Field label="Source"><select value={importSource} onChange={(event)=>setImportSource(event.target.value)} className="h-10 w-full rounded-xl border border-white/10 bg-slate-950 px-3 text-sm text-white"><option value="linkedin">LinkedIn</option><option value="aicte_internship">AICTE internship</option></select></Field><Field label="CSV or XLSX export"><input type="file" accept=".csv,.xlsx" onChange={(event)=>setImportFile(event.target.files?.[0] || null)} className="block w-full text-sm text-slate-300" /></Field></div><Field label="Column mapping (JSON: source header → canonical field)"><textarea value={importMapping} onChange={(event)=>setImportMapping(event.target.value)} rows={3} placeholder={'{"First Name":"candidate_name","Email":"email","Application ID":"source_reference","Job Title":"job_role"}'} className="mt-3 w-full rounded-xl border border-white/10 bg-slate-950/60 p-3 font-mono text-xs text-white" /></Field><p className="mt-2 text-xs text-slate-500">Canonical fields: applicant_id, source_reference, candidate_name, email, phone, job_role, requirement_id, skills, status.</p><Button className="mt-3" disabled={!importFile || busy} onClick={()=>void importApplicantExport()}>{busy ? "Importing…" : "Import applicants"}</Button></section><section className={card}><h2 className="font-semibold text-white">Company website intake</h2><p className={`${muted} mt-2`}>Embed the hosted apply experience. Keep the API key on your server; never place it in public browser code.</p><Link href="/careers" className="mt-3 inline-flex text-sm text-indigo-300 hover:text-white">Open hosted careers page →</Link><div className="mt-4 grid gap-4 md:grid-cols-2"><div><p className="text-xs font-semibold uppercase tracking-wider text-slate-500">Iframe snippet</p><pre className="mt-2 overflow-x-auto rounded-xl bg-slate-950 p-3 text-xs text-indigo-200">{`<iframe src="${typeof window !== "undefined" ? window.location.origin : ""}/careers" title="Careers" width="100%" height="800"></iframe>`}</pre></div><div><p className="text-xs font-semibold uppercase tracking-wider text-slate-500">Server webhook URL</p><p className="mt-2 break-all rounded-xl bg-slate-950 p-3 font-mono text-xs text-indigo-200">{API}/api/intake/webhook</p><p className="mt-2 text-xs text-slate-500">POST multipart form: requirement_id, applicant_name, applicant_email, consent_for_ai=true, file. Include X-API-Key on server requests.</p></div></div><div className="mt-4"><Button disabled={keyBusy} onClick={()=>void generateIntakeKey()}>{keyBusy ? "Generating…" : intakeKey ? "Rotate API key" : "Generate API key"}</Button>{intakeKey && <p className="mt-2 break-all rounded-xl border border-amber-300/20 bg-amber-300/5 p-3 font-mono text-xs text-amber-100">{intakeKey}</p>}</div></section><section className={card}><h2 className="font-semibold text-white">Registered connectors</h2>{connectors.length === 0 && !loading && !error && <p className={`${muted} mt-3`}>The backend returned no registered connectors.</p>}</section></>}
    {kind === "profile" && !loading && !error && <section className={`${card} max-w-2xl`}>{rows.map((row,index)=><dl key={index} className="grid gap-4 sm:grid-cols-2">{([["Name",row.name],["Email",row.email],["Role",row.role],["User ID",row.user_id]] as Array<[string,unknown]>).map(([label,value])=><div key={label}><dt className="text-xs uppercase tracking-wider text-slate-500">{label}</dt><dd className="mt-1 text-sm text-white">{typeof value === "string" ? value : "Not provided"}</dd></div>)}</dl>)}</section>}
    {kind === "settings" && <section className={card}><h2 className="font-semibold text-white">Workspace settings</h2><p className={`${muted} mt-2`}>Account settings are read from your authenticated profile. Organization-wide preferences are not exposed by the current backend API.</p><p className="mt-3 text-sm text-slate-300">Signed in as {user?.email || "unknown user"} · {user?.role || "role unavailable"}</p></section>}
    {loading ? <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3" aria-label={`Loading ${title.toLowerCase()}`}>{[1,2,3].map((n)=><div key={n} className="h-44 animate-pulse rounded-2xl border border-white/10 bg-slate-900/70" />)}</div> : error ? <StateNotice tone="error">{error}</StateNotice> : filteredRows.length === 0 && !["jobs","job","knowledge","integrations","profile","settings"].includes(kind) ? <StateNotice>{kind === "approvals" ? "No pending approvals are currently returned by the backend. No candidate has been rejected automatically." : kind === "waiting" ? "No waiting-list candidates are currently returned by the backend." : kind === "interviews" ? "No interviews were returned for your requirements." : `No ${title.toLowerCase()} records were returned by the backend.`}</StateNotice> : !["job","knowledge","integrations","profile","settings"].includes(kind) && filteredRows.length > 0 ? <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{filteredRows.map((row,index)=>{
      const rowId=getString(row,["requirement_id","job_id","interview_id","id"],"");
      if (["talent","shortlisted","waiting"].includes(kind)) return renderCandidate(row,index);
      if (kind === "jobs") return <article key={rowId||index} className={card}><div className="flex items-start justify-between gap-2"><h2 className="font-semibold text-white">{getString(row,["job_role","title","name"])}</h2><Badge>{getString(row,["status","source"],"Open")}</Badge></div><p className={`${muted} mt-2`}>{getString(row,["location"],"Location not specified")}</p><p className="mt-3 line-clamp-3 text-sm text-slate-300">{getString(row,["job_description","description"],"No description provided.")}</p><Link href={`/jobs/${encodeURIComponent(rowId)}`} className="mt-4 inline-flex text-sm text-indigo-300 hover:text-white">View job →</Link></article>;
      if (kind === "interviews" || kind === "interview") return renderInterview(row,index);
      if (kind === "meetings") return <article key={rowId||index} className={card}><h2 className="font-semibold text-white">{getString(row,["title","meeting_title"],"Scheduled meeting")}</h2><p className={`${muted} mt-2`}>Scheduled: {getString(row,["scheduled_at"],"Time unavailable")}</p><div className="mt-3"><Badge>{getString(row,["status"],"Status unavailable")}</Badge></div><p className="mt-3 break-all text-sm text-slate-400">{getString(row,["url"],"Meeting link unavailable")}</p></article>;
      if (kind === "approvals") return <article key={rowId||index} className={card}><h2 className="font-semibold text-white">{getString(row,["candidate_name","name","title"],"Decision required")}</h2><p className="mt-2 text-sm text-slate-300">AI recommendation: {getString(row,["recommendation"],"No recommendation provided.")}</p><p className="mt-2 text-sm text-slate-400">{getString(row,["reasoning","explanation"],"Reasoning not provided by backend.")}</p><div className="mt-4 flex gap-2"><Button disabled={busy} onClick={()=>void decideInterview(rowId,"approve")}>Approve</Button><Button variant="outline" disabled={busy} onClick={()=>void decideInterview(rowId,"reject")}>Reject</Button></div></article>;
      return <article key={rowId||index} className={card}><h2 className="font-semibold text-white">{getString(row,["title","name","summary","meeting_title","connector","slug"],"Workspace record")}</h2><p className="mt-2 text-sm text-slate-300">{getString(row,["description","status","email","role","scheduled_at","url"],JSON.stringify(row))}</p>{kind === "integrations" && <Badge>{getString(row,["status","health"],"Registered")}</Badge>}</article>;
    })}</div> : null}
    {kind === "talent" && applications.length > 0 && <section className={card}><h2 className="font-semibold text-white">Recent intake results</h2><div className="mt-3 grid gap-2 sm:grid-cols-2">{applications.slice(0,12).map((application)=><div key={application.application_id} className="rounded-xl bg-slate-950/70 p-3"><div className="flex justify-between gap-2"><span className="truncate text-sm text-slate-200">{application.applicant_name || application.applicant_email || application.application_id}</span><Badge>{application.status}</Badge></div><p className="mt-1 text-xs text-slate-500">Match score: {application.match_score ?? "—"} · Source: {application.source}</p></div>)}</div></section>}
    {decision && <div role="dialog" aria-modal="true" aria-labelledby="explain-title" className="fixed inset-0 z-[60] grid place-items-center bg-black/70 p-4"><section className="w-full max-w-lg rounded-2xl border border-white/10 bg-slate-900 p-6"><div className="flex justify-between"><h2 id="explain-title" className="text-lg font-semibold text-white">AI explanation · {String(decision.title)}</h2><button aria-label="Close explanation" onClick={()=>setDecision(null)} className="text-slate-400"><X /></button></div><p className="mt-4 text-sm text-slate-200">Recommendation: {String(decision.recommendation)}</p><p className="mt-2 whitespace-pre-wrap text-sm text-slate-400">{String(decision.reasoning)}</p><Button className="mt-5" onClick={()=>setDecision(null)}>Close</Button></section></div>}
  </main></AppShell>;
}
