"use client";

import { FormEvent, useEffect, useState } from "react";
import { CalendarClock, CheckCircle2, Loader2, Mail, Save, Send, ShieldCheck } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  candidatePoolApi,
  CandidatePoolApiError,
  HiringRequirement,
  HRUser,
  InterviewQuestion,
  InterviewRecord,
  ShortlistEntry,
} from "@/services/CandidatePoolAPI";

type Props = {
  requirementId: string;
  shortlist: ShortlistEntry[];
  initialInterviewId?: string;
};

function message(error: unknown) {
  if (error instanceof CandidatePoolApiError) {
    if (error.code === "interview_ai_unavailable") return "The interview AI is unavailable. Try again later.";
    if (error.code === "persistence_not_configured") return "Database persistence is not configured for interviews.";
    if (error.code === "slot_outside_manager_working_hours") return "Choose a weekday time within the configured working hours.";
    if (error.code === "slot_conflicts_with_existing_interview") return "That time conflicts with another interview. Choose a slot at least 15 minutes away.";
    if (error.code === "scheduled_at_must_be_in_the_future") return "Choose a future interview time.";
    if (error.code === "interview_requires_30_day_notice") return "Choose a date at least 30 days ahead so the candidate has time to prepare.";
    if (error.code === "candidate_must_be_shortlisted") return "Only shortlisted candidates can be scheduled for this interview.";
    if (error.code === "candidate_email_required") return "This candidate needs an email address before an invitation can be sent.";
    if (error.code === "google_calendar_not_configured") return "Google Calendar OAuth is not configured on the backend.";
    if (error.code === "hiring_manager_must_be_authorized_hr") return "Choose an active admin or HR manager.";
    if (error.code === "report_recipient_must_be_authorized_hr") return "Report recipients must be active admin or HR-manager accounts.";
  }
  return "The interview request could not be completed. Check the settings and try again.";
}

function localDateTimeWithNotice() {
  const date = new Date();
  date.setDate(date.getDate() + 31);
  while (date.getDay() === 0 || date.getDay() === 6) date.setDate(date.getDate() + 1);
  date.setHours(10, 0, 0, 0);
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 16);
}

export default function InterviewWorkflowPanel({ requirementId, shortlist, initialInterviewId }: Props) {
  const [requirement, setRequirement] = useState<HiringRequirement | null>(null);
  const [hrUsers, setHrUsers] = useState<HRUser[]>([]);
  const [interviews, setInterviews] = useState<InterviewRecord[]>([]);
  const [selectedCandidateId, setSelectedCandidateId] = useState("");
  const [scheduledAt, setScheduledAt] = useState(localDateTimeWithNotice());
  const [draft, setDraft] = useState<InterviewRecord | null>(null);
  const [questions, setQuestions] = useState<InterviewQuestion[]>([]);
  const [report, setReport] = useState<InterviewRecord | null>(null);
  const [recipientsInput, setRecipientsInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const refresh = async () => {
    const [job, list] = await Promise.all([
      candidatePoolApi.getRequirement(requirementId),
      candidatePoolApi.getInterviews(requirementId),
    ]);
    setRequirement(job);
    setRecipientsInput((job.report_recipients || []).join(", "));
    setInterviews(list.interviews);
  };

  useEffect(() => {
    let active = true;
    Promise.all([
      candidatePoolApi.getRequirement(requirementId),
      candidatePoolApi.getInterviews(requirementId),
      candidatePoolApi.listHRUsers(),
    ]).then(async ([job, list, users]) => {
      if (!active) return;
      setRequirement(job);
      setRecipientsInput((job.report_recipients || []).join(", "));
      setInterviews(list.interviews);
      setHrUsers(users);
      if (initialInterviewId) {
        const selected = await candidatePoolApi.getInterview(initialInterviewId);
        if (active) setReport(selected);
      }
    }).catch((cause) => { if (active) setError(message(cause)); });
    return () => { active = false; };
  }, [requirementId, initialInterviewId]);

  const saveSettings = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!requirement) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const updated = await candidatePoolApi.updateInterviewSettings(requirementId, {
        hiring_manager_id: requirement.hiring_manager_id || undefined,
        report_recipients: recipientsInput.split(",").map((item) => item.trim()).filter(Boolean),
        interview_question_count: requirement.interview_question_count ?? 6,
        timezone: requirement.timezone || "Asia/Kolkata",
        working_hours_start: requirement.working_hours_start || "10:00",
        working_hours_end: requirement.working_hours_end || "18:00",
      });
      setRequirement(updated);
      setRecipientsInput((updated.report_recipients || []).join(", "));
      setNotice("Interview settings saved.");
    } catch (cause) { setError(message(cause)); }
    finally { setBusy(false); }
  };

  const connectGoogleCalendar = async () => {
    setBusy(true); setError("");
    try {
      window.location.assign(await candidatePoolApi.googleCalendarAuthorizationUrl());
    } catch (cause) { setError(message(cause)); setBusy(false); }
  };

  const createDraft = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!requirementId || !selectedCandidateId || !requirement) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const created = await candidatePoolApi.createInterview({
        requirement_id: requirementId,
        candidate_profile_id: selectedCandidateId,
        scheduled_at: new Date(scheduledAt).toISOString(),
        question_count: requirement.interview_question_count || 6,
      });
      setDraft(created);
      setQuestions(created.questions);
      setNotice("Draft questions are ready for HR review. No email has been sent yet.");
    } catch (cause) { setError(message(cause)); }
    finally { setBusy(false); }
  };

  const approveAndSendConsent = async () => {
    if (!draft) return;
    const count = questions.filter((item) => item.category === "experience").length;
    if (questions.length !== draft.question_count || count !== 1) {
      setError("Keep the configured number of questions and exactly one experience question.");
      return;
    }
    if (!window.confirm("Approve these questions and email the candidate a consent link? The interview link is sent only after the candidate consents.")) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await candidatePoolApi.updateInterviewQuestions(draft.interview_id, questions);
      const approved = await candidatePoolApi.approveInterview(draft.interview_id);
      setDraft(approved.interview);
      setNotice("Consent email queued. The candidate must consent before the interview link is sent.");
      await refresh();
    } catch (cause) { setError(message(cause)); }
    finally { setBusy(false); }
  };

  const openReport = async (interviewId: string) => {
    setBusy(true); setError("");
    try { setReport(await candidatePoolApi.getInterview(interviewId)); }
    catch (cause) { setError(message(cause)); }
    finally { setBusy(false); }
  };

  const downloadReport = async () => {
    if (!report) return;
    setBusy(true); setError("");
    try {
      const file = await candidatePoolApi.downloadInterviewReport(report.interview_id);
      const url = URL.createObjectURL(file);
      const link = document.createElement("a");
      link.href = url;
      link.download = `interview-${report.interview_id}.pdf`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (cause) { setError(message(cause)); }
    finally { setBusy(false); }
  };

  if (!requirement) return <Card><CardContent className="p-5 text-sm text-slate-400">{error ? <p role="alert" className="text-red-200">{error}</p> : "Loading interview settings…"}</CardContent></Card>;

  return <section className="space-y-4">
    <Card>
      <CardHeader><CardTitle className="flex items-center gap-2"><CalendarClock className="text-primary-300" /> AI first-round interview settings</CardTitle></CardHeader>
      <CardContent className="space-y-4">
        <p className="text-sm text-slate-400">Default: six job-specific questions (five skill questions and one resume-specific experience question). Candidates are emailed a consent link first; the interview link is sent only after consent. Schedule at least 30 days ahead so candidates have time to prepare.</p>
        <form onSubmit={saveSettings} className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          <label className="grid gap-1 text-sm text-slate-300"><span>Hiring manager</span>
            <select className="h-10 rounded-md border border-white/10 bg-slate-950 px-3 text-white" value={requirement.hiring_manager_id || ""} onChange={(event) => setRequirement({ ...requirement, hiring_manager_id: event.target.value || undefined })}>
              <option value="">Use job creator</option>
              {hrUsers.map((person) => <option key={person.user_id} value={person.user_id}>{person.name} ({person.email})</option>)}
            </select>
          </label>
          <label className="grid gap-1 text-sm text-slate-300"><span>Questions per interview (3–12)</span><Input type="number" min={3} max={12} value={requirement.interview_question_count ?? 6} onChange={(event) => setRequirement({ ...requirement, interview_question_count: Number(event.target.value) })} /></label>
          <label className="grid gap-1 text-sm text-slate-300"><span>Time zone</span><Input value={requirement.timezone || "Asia/Kolkata"} onChange={(event) => setRequirement({ ...requirement, timezone: event.target.value })} /></label>
          <label className="grid gap-1 text-sm text-slate-300"><span>Working hours start</span><Input type="time" value={requirement.working_hours_start || "10:00"} onChange={(event) => setRequirement({ ...requirement, working_hours_start: event.target.value })} /></label>
          <label className="grid gap-1 text-sm text-slate-300"><span>Working hours end</span><Input type="time" value={requirement.working_hours_end || "18:00"} onChange={(event) => setRequirement({ ...requirement, working_hours_end: event.target.value })} /></label>
          <label className="grid gap-1 text-sm text-slate-300 md:col-span-2 xl:col-span-3"><span>Additional authorized HR report recipients (comma-separated emails)</span><Input value={recipientsInput} onChange={(event) => setRecipientsInput(event.target.value)} placeholder="hr.manager@company.com" /></label>
          <div className="flex flex-wrap items-end gap-2"><Button type="submit" disabled={busy}><Save size={16} /> Save settings</Button><Button type="button" variant="outline" disabled={busy} onClick={connectGoogleCalendar}>Connect Google Calendar</Button></div>
        </form>
      </CardContent>
    </Card>

    <Card>
      <CardHeader><CardTitle className="flex items-center gap-2"><Mail className="text-primary-300" /> Prepare an interview</CardTitle></CardHeader>
      <CardContent>
        {shortlist.length === 0 ? <p className="text-sm text-slate-400">Shortlist a candidate first.</p> : <form onSubmit={createDraft} className="grid gap-4 md:grid-cols-3">
          <label className="grid gap-1 text-sm text-slate-300"><span>Shortlisted candidate</span>
            <select required className="h-10 rounded-md border border-white/10 bg-slate-950 px-3 text-white" value={selectedCandidateId} onChange={(event) => setSelectedCandidateId(event.target.value)}>
              <option value="">Choose candidate</option>
              {shortlist.map((entry) => <option key={entry.candidate_profile_id} value={entry.candidate_profile_id}>{entry.candidate.name || "Unnamed candidate"}</option>)}
            </select>
          </label>
          <label className="grid gap-1 text-sm text-slate-300"><span>Proposed interview time (30+ days ahead)</span><Input required type="datetime-local" value={scheduledAt} onChange={(event) => setScheduledAt(event.target.value)} /></label>
          <div className="flex items-end"><Button type="submit" disabled={busy || !selectedCandidateId}><CalendarClock size={16} /> Generate question draft</Button></div>
        </form>}
        <p className="mt-3 text-xs text-slate-500">The local demo calendar creates a saved placeholder event. Connect Google Calendar above for production scheduling. Times must be within the manager’s weekday working hours; slots are 30 minutes with a 15-minute buffer.</p>
      </CardContent>
    </Card>

    {draft && draft.status === "questions_pending_review" && <Card>
      <CardHeader><CardTitle>Review questions for {draft.candidate_name || "candidate"}</CardTitle></CardHeader>
      <CardContent className="space-y-4">
        {questions.map((question, index) => <label key={question.question_id} className="grid gap-2 text-sm text-slate-300">
          <span>{index + 1}. {question.category === "experience" ? "Resume-specific experience" : `Skill: ${question.skill}`} · {question.difficulty}</span>
          <textarea className="min-h-20 rounded-md border border-white/10 bg-slate-950 p-3 text-white" maxLength={800} value={question.question} onChange={(event) => setQuestions((items) => items.map((item, position) => position === index ? { ...item, question: event.target.value } : item))} />
        </label>)}
        <p className="text-xs text-slate-500">Each answer is limited to 3 minutes. Candidates are asked for 2–4 sentences. Any follow-up is added only when an answer needs clarification.</p>
        <Button onClick={approveAndSendConsent} disabled={busy}><Send size={16} /> Approve & email consent link</Button>
      </CardContent>
    </Card>}

    {error && <p role="alert" className="rounded-lg border border-red-400/30 bg-red-500/10 p-3 text-sm text-red-200">{error}</p>}
    {notice && <p role="status" className="flex items-center gap-2 rounded-lg border border-emerald-400/30 bg-emerald-500/10 p-3 text-sm text-emerald-200"><CheckCircle2 size={16} />{notice}</p>}

    <Card>
      <CardHeader><CardTitle>Interview history</CardTitle></CardHeader>
      <CardContent className="space-y-2">
        {interviews.length === 0 ? <p className="text-sm text-slate-400">No interviews prepared for this job yet.</p> : interviews.map((item) => <div key={item.interview_id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-white/10 p-3">
          <div><p className="font-medium text-white">{item.candidate_name || "Candidate"} <Badge variant="outline">{item.status.replace(/_/g, " ")}</Badge></p><p className="text-xs text-slate-400">{new Date(item.scheduled_at).toLocaleString()} · Consent: {item.consent_status}</p></div>
          {item.status === "completed" && <Button size="sm" variant="outline" onClick={() => openReport(item.interview_id)} disabled={busy}><ShieldCheck size={15} /> View report</Button>}
        </div>)}
      </CardContent>
    </Card>

    {busy && <div className="flex items-center gap-2 text-xs text-slate-500"><Loader2 size={14} className="animate-spin" /> Working…</div>}
    {report && <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/80 p-4" role="dialog" aria-modal="true">
      <Card className="max-h-[90vh] w-full max-w-3xl overflow-y-auto">
        <CardHeader className="flex-row items-start justify-between"><div><CardTitle>Interview report · {report.candidate_name || "Candidate"}</CardTitle><p className="mt-1 text-xs text-slate-400">{report.job_title}</p></div><div className="flex gap-2"><Button variant="outline" size="sm" onClick={downloadReport} disabled={busy}>Download PDF</Button><Button variant="ghost" size="sm" onClick={() => setReport(null)}>Close</Button></div></CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm text-slate-200">{report.report?.summary}</p>
          <p className="text-xs font-medium text-amber-200">{report.report?.recommendation}</p>
          <div className="flex flex-wrap gap-2">{Object.entries(report.report?.rubric_scores || {}).map(([label, score]) => <Badge key={label} variant="outline">{label}: {score}/5</Badge>)}</div>
          {report.report?.concerns?.length ? <div><h3 className="font-medium text-white">Concerns</h3><ul className="list-disc pl-5 text-sm text-slate-300">{report.report.concerns.map((item, index) => <li key={index}>{item}</li>)}</ul></div> : null}
          <div className="space-y-3"><h3 className="font-medium text-white">Transcript</h3>{(report.answers || []).map((item, index) => <div key={`${item.question_id}-${index}`} className="rounded-lg border border-white/10 p-3"><p className="text-sm font-medium text-slate-100">{String(item.question || "")}</p><p className="mt-2 text-sm text-slate-300">{String(item.answer || "[Timed out]")}</p></div>)}</div>
          <p className="text-xs text-slate-500">{report.report?.disclaimer}</p>
        </CardContent>
      </Card>
    </div>}
  </section>;
}
