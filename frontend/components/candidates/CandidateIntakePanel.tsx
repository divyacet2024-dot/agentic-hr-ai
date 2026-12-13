"use client";

import { useEffect, useState } from "react";
import { FileUp, Loader2, MailCheck, RefreshCw, Search, Users } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { CandidateApplication, CandidatePoolApiError, HiringRequirement, candidatePoolApi } from "@/services/CandidatePoolAPI";

type Props = { requirementId?: string | null };

function getError(error: unknown) {
  if (error instanceof CandidatePoolApiError && error.status === 403) return "Your account cannot manage resume intake.";
  if (error instanceof CandidatePoolApiError && error.code === "careers_mailbox_not_configured") return "Careers mailbox IMAP settings are not configured.";
  return "The intake request failed. Check the file, job, and backend configuration.";
}

export default function CandidateIntakePanel({ requirementId }: Props) {
  const [requirements, setRequirements] = useState<HiringRequirement[]>([]);
  const [applications, setApplications] = useState<CandidateApplication[]>([]);
  const [targetRequirementId, setTargetRequirementId] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [screen, setScreen] = useState<Awaited<ReturnType<typeof candidatePoolApi.screenApplicants>> | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const refresh = async () => {
    const [jobs, submitted] = await Promise.all([
      candidatePoolApi.listRequirements(),
      candidatePoolApi.listApplications(targetRequirementId || undefined),
    ]);
    setRequirements(jobs);
    setApplications(submitted);
  };

  useEffect(() => {
    if (requirementId) setTargetRequirementId(requirementId);
  }, [requirementId]);

  useEffect(() => {
    let active = true;
    candidatePoolApi.listRequirements()
      .then((jobs) => {
        if (!active) return;
        setRequirements(jobs);
      })
      .catch((cause) => { if (active) setError(getError(cause)); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    let active = true;
    candidatePoolApi.listApplications(targetRequirementId || undefined)
      .then((submitted) => { if (active) setApplications(submitted); })
      .catch((cause) => { if (active) setError(getError(cause)); });
    return () => { active = false; };
  }, [targetRequirementId]);

  const upload = async () => {
    if (!files.length) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await candidatePoolApi.bulkUpload(files, targetRequirementId || undefined);
      setNotice(`${result.queued} resume(s) queued; ${result.duplicates} duplicate(s); ${result.failed} failed.`);
      setFiles([]);
      const input = document.getElementById("hr-resume-bulk") as HTMLInputElement | null;
      if (input) input.value = "";
      await refresh();
    } catch (cause) { setError(getError(cause)); }
    finally { setBusy(false); }
  };

  const pollMailbox = async () => {
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await candidatePoolApi.pollCareersMailbox();
      setNotice(`Mailbox checked: ${result.handled} message(s) processed, ${result.failed} failed.`);
      await refresh();
    } catch (cause) { setError(getError(cause)); }
    finally { setBusy(false); }
  };

  const screenApplicants = async () => {
    if (!targetRequirementId) return;
    setBusy(true); setError(""); setNotice("");
    try {
      setScreen(await candidatePoolApi.screenApplicants(targetRequirementId));
    } catch (cause) { setError(getError(cause)); }
    finally { setBusy(false); }
  };

  return <section className="space-y-4">
    <Card>
      <CardHeader><CardTitle className="flex items-center gap-2"><FileUp className="text-primary-300" /> Resume intake</CardTitle></CardHeader>
      <CardContent className="space-y-4">
        <p className="text-sm text-slate-400">Upload resumes into the shared talent pool, or associate them with a job. Parsing and job matching run in the background.</p>
        <div className="grid gap-4 md:grid-cols-2">
          <label className="grid gap-1.5 text-sm text-slate-300"><span>Apply to</span>
            <select value={targetRequirementId} onChange={(event) => { setTargetRequirementId(event.target.value); setScreen(null); }} className="h-10 rounded-md border border-white/10 bg-slate-950 px-3 text-white">
              <option value="">General talent pool</option>
              {requirements.map((job) => <option key={job.requirement_id} value={job.requirement_id}>{job.job_role || "Untitled job"}</option>)}
            </select>
          </label>
          <label className="grid gap-1.5 text-sm text-slate-300"><span>Resumes (PDF/DOCX; up to 50 at a time)</span>
            <input id="hr-resume-bulk" type="file" multiple accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document" onChange={(event) => setFiles(Array.from(event.target.files || []))} className="block h-10 w-full rounded-md border border-white/10 bg-slate-950 px-3 py-1.5 text-sm text-slate-200 file:mr-3 file:rounded file:border-0 file:bg-slate-800 file:px-3 file:py-1 file:text-slate-100" />
          </label>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button onClick={upload} disabled={busy || files.length === 0}><FileUp size={16} /> Upload {files.length ? `${files.length} resume(s)` : "resumes"}</Button>
          <Button variant="outline" onClick={pollMailbox} disabled={busy}><MailCheck size={16} /> Poll careers mailbox</Button>
          <Button variant="outline" onClick={() => { setBusy(true); refresh().catch((cause) => setError(getError(cause))).finally(() => setBusy(false)); }} disabled={busy}><RefreshCw size={16} /> Refresh intake</Button>
          {targetRequirementId && <Button variant="outline" onClick={screenApplicants} disabled={busy}><Search size={16} /> Screen job applicants</Button>}
        </div>
        {error && <p role="alert" className="rounded-lg border border-red-400/30 bg-red-500/10 p-3 text-sm text-red-200">{error}</p>}
        {notice && <p role="status" className="rounded-lg border border-emerald-400/30 bg-emerald-500/10 p-3 text-sm text-emerald-200">{notice}</p>}
      </CardContent>
    </Card>

    {screen && <Card>
      <CardHeader><CardTitle className="flex items-center gap-2"><Users className="text-primary-300" /> Screening results</CardTitle></CardHeader>
      <CardContent className="space-y-3">
        <p className="text-sm text-slate-400">Qualified job applicants: {screen.qualified_job_applicants} / {screen.headcount}. Wider talent pool searched: {screen.wider_pool_searched ? "yes" : "no"}.</p>
        {screen.ranked_candidates.map((candidate) => <div key={`${candidate.screening_scope}-${candidate.candidate_id}`} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-white/10 p-3">
          <div><p className="font-medium text-white">{candidate.name || "Candidate"}</p><p className="text-xs text-slate-400">{candidate.skills.join(" · ") || "Skills not specified"}</p></div>
          <div className="flex items-center gap-2"><Badge variant="outline">{candidate.screening_scope === "job_applicant" ? "Job applicant" : "Wider talent pool"}</Badge><Badge variant="success">{Math.round(candidate.score || 0)}%</Badge></div>
        </div>)}
        {screen.ranked_candidates.length === 0 && <p className="text-sm text-slate-400">No candidates met the current matching threshold.</p>}
      </CardContent>
    </Card>}

    <Card>
      <CardHeader><CardTitle>Recent applications</CardTitle></CardHeader>
      <CardContent className="space-y-2">
        {applications.length === 0 ? <p className="text-sm text-slate-400">No resume applications are available for this selection yet.</p> : applications.slice(0, 20).map((application) => <div key={application.application_id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-white/10 p-3">
          <div><p className="font-medium text-white">{application.applicant_name || application.applicant_email || "Applicant"}</p><p className="text-xs text-slate-400">{application.source.replace(/_/g, " ")} · {application.status}</p></div>
          <div className="flex items-center gap-2"><Badge variant="outline">{application.requirement_id ? "Job application" : "General pool"}</Badge>{application.match_score != null && <Badge variant="success">{Math.round(application.match_score)}%</Badge>}</div>
        </div>)}
      </CardContent>
    </Card>
    {busy && <div className="flex items-center gap-2 text-xs text-slate-500"><Loader2 size={14} className="animate-spin" /> Processing…</div>}
  </section>;
}
