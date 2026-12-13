"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import AppShell from "@/components/layout/AppShell";
import AIExecutiveHome from "@/components/AIExecutiveHome";
import { workspaceRequest } from "@/services/WorkspaceAPI";
import { useAuth } from "@/contexts/AuthContext";

type FeedItem = { message?: string; description?: string; type?: string; timestamp?: string };
type ApplicantStats = { total: number; has_data: boolean; shortlisted: number; hired: number; per_source: Array<{ source: string; label: string; count: number }>; per_role: Array<{ role: string; count: number }>; per_day: Array<{ date: string; count: number }> };
type SourceConnector = { source: string; label: string; status: string; configured: boolean; enabled: boolean; last_sync_at: string | null; setup_instructions: string; demo: boolean };
type DemoSeedResult = { candidates: number; shortlisted: number; waiting_list: number; requirements: Array<{ job_role: string; requirement_id: string }> };
export default function DashboardWorkspace() {
  const { user, isLoading: authLoading } = useAuth();
  const [kpis, setKpis] = useState<Record<string, unknown> | null>(null);
  const [approvals, setApprovals] = useState<Record<string, unknown> | null>(null);
  const [feed, setFeed] = useState<FeedItem[]>([]);
  const [applicantStats, setApplicantStats] = useState<ApplicantStats | null>(null);
  const [sourceConnectors, setSourceConnectors] = useState<SourceConnector[]>([]);
  const [syncing, setSyncing] = useState(false);
  const [syncNotice, setSyncNotice] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const [demoBusy, setDemoBusy] = useState(false);
  const [demoNotice, setDemoNotice] = useState("");
  const [demoRequirements, setDemoRequirements] = useState<DemoSeedResult["requirements"]>([]);
  useEffect(() => {
    if (authLoading) return;
    if (!user) {
      setError("Sign in to view the dashboard.");
      setLoading(false);
      return;
    }

    let active = true;
    const load = async () => {
      setError("");
      try {
        const [kpiData, approvalData, feedData, stats, connectors] = await Promise.all([
          workspaceRequest<Record<string, unknown>>("/api/dashboard/kpis"),
          workspaceRequest<Record<string, unknown>>("/api/dashboard/approvals"),
          workspaceRequest<Record<string, unknown>>("/api/dashboard/activity-feed"),
          workspaceRequest<ApplicantStats>("/api/stats/applicants"),
          workspaceRequest<{ connectors: SourceConnector[] }>("/api/applicants/connectors"),
        ]);
        if (active) {
          setKpis(kpiData); setApprovals(approvalData);
          setFeed(Array.isArray(feedData.events) ? feedData.events as FeedItem[] : []);
          setApplicantStats(stats); setSourceConnectors(connectors.connectors || []);
        }
      } catch (cause) { if (active) setError(cause instanceof Error ? cause.message : "Dashboard data unavailable."); }
      finally { if (active) setLoading(false); }
    };
    void load(); const timer = window.setInterval(() => void load(), 30000);
    return () => { active = false; window.clearInterval(timer); };
  }, [authLoading, user, refreshKey]);
  async function seedDemoDataset() {
    setDemoBusy(true); setDemoNotice("");
    try {
      const result = await workspaceRequest<DemoSeedResult>("/api/demo/seed", { method: "POST" });
      setDemoRequirements(result.requirements);
      setDemoNotice(`Demo data ready: ${result.candidates} fictional applicants, ${result.shortlisted} shortlisted, and ${result.waiting_list} on the waiting list.`);
      setRefreshKey((value) => value + 1);
    } catch (cause) { setDemoNotice(cause instanceof Error ? cause.message : "Could not load demo data."); }
    finally { setDemoBusy(false); }
  }
  async function sendDemoTestEmail() {
    if (!window.confirm("Approve and send one [DEMO] test message to divyacet2024@gmail.com? No candidates will be contacted.")) return;
    setDemoBusy(true); setDemoNotice("");
    try {
      const result = await workspaceRequest<{ status: string; recipient: string }>("/api/demo/test-email", {
        method: "POST", body: JSON.stringify({ approved: true }),
      });
      setDemoNotice(result.status === "sent"
        ? `[DEMO] test email sent to ${result.recipient}.`
        : `[DEMO] email logged for ${result.recipient}, but not sent. Configure the mail provider to deliver it.`);
      setRefreshKey((value) => value + 1);
    } catch (cause) { setDemoNotice(cause instanceof Error ? cause.message : "Could not send the demo test email."); }
    finally { setDemoBusy(false); }
  }
  async function syncApplicantSources() {
    setSyncing(true); setSyncNotice("");
    try {
      const result = await workspaceRequest<{ results: Array<{ source: string; status: string; created: number; duplicates: number; failed: number }> }>("/api/applicants/sync", { method: "POST" });
      const created = result.results.reduce((sum, item) => sum + item.created, 0);
      const duplicates = result.results.reduce((sum, item) => sum + item.duplicates, 0);
      const failed = result.results.reduce((sum, item) => sum + item.failed, 0);
      setSyncNotice(`Sync finished: ${created} added, ${duplicates} duplicates, ${failed} failed.`);
      const [stats, connectors] = await Promise.all([
        workspaceRequest<ApplicantStats>("/api/stats/applicants"),
        workspaceRequest<{ connectors: SourceConnector[] }>("/api/applicants/connectors"),
      ]);
      setApplicantStats(stats); setSourceConnectors(connectors.connectors || []);
    } catch (cause) { setSyncNotice(cause instanceof Error ? cause.message : "Applicant sync failed."); }
    finally { setSyncing(false); }
  }
  const maxDaily = Math.max(1, ...(applicantStats?.per_day.map((item) => item.count) || []));
  const maxSource = Math.max(1, ...(applicantStats?.per_source.map((item) => item.count) || []));
  const cards: Array<[string, string | number]> = [
    ["Interviews this week", typeof kpis?.interviews_this_week === "number" ? kpis.interviews_this_week : "—"],
    ["Pending approvals", typeof approvals?.total === "number" ? approvals.total : "—"],
    ["Time to hire", typeof kpis?.time_to_hire_days === "number" ? `${kpis.time_to_hire_days} days` : "—"],
    ["Activity events", feed.length],
  ];
  return <AppShell><main className="mx-auto max-w-[1500px] space-y-6 p-4 sm:p-6 lg:p-8">
    <header className="flex flex-wrap items-end justify-between gap-4"><div><p className="text-xs font-semibold uppercase tracking-[0.2em] text-indigo-300">Recruiting command center</p><h1 className="mt-2 text-3xl font-semibold text-white">Hiring workspace</h1><p className="mt-2 text-sm text-slate-400">AI-supported workflows with human decisions at every important stage.</p></div><Link href="/jobs?new=1" className="rounded-xl bg-indigo-500 px-4 py-2.5 text-sm font-semibold text-white">Create a job</Link></header>
    {(user?.role === "admin" || user?.role === "hr_manager") && <section className="space-y-4 rounded-2xl border border-indigo-300/20 bg-indigo-500/5 p-5">
      <div><h2 className="font-semibold text-white">Manager demo controls</h2><p className="mt-1 text-sm text-slate-400">Load 100 clearly labeled synthetic resumes across three roles, with a reviewable shortlist. HR must approve each candidate and interview action. LinkedIn applicant data is limited to the simulated feed or authorized exports—no page scraping.</p></div>
      <div className="flex flex-wrap gap-3"><button type="button" disabled={demoBusy} onClick={() => void seedDemoDataset()} className="rounded-xl bg-indigo-500 px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-50">{demoBusy ? "Working…" : "Load demo applicants"}</button><button type="button" disabled={demoBusy} onClick={() => void sendDemoTestEmail()} className="rounded-xl border border-white/15 px-4 py-2.5 text-sm font-semibold text-slate-100 disabled:opacity-50">Approve & send [DEMO] email</button></div>
      {demoNotice && <p role="status" className="text-sm text-slate-200">{demoNotice}</p>}
      {demoRequirements.length > 0 && <div className="flex flex-wrap gap-2">{demoRequirements.map((item) => <Link key={item.requirement_id} href={`/candidates?requirement=${encodeURIComponent(item.requirement_id)}`} className="rounded-lg border border-white/10 px-3 py-2 text-sm text-indigo-200 hover:bg-white/5">Review {item.job_role} candidates</Link>)}</div>}
      <p className="text-xs text-slate-500">The backend checks applicant sources every 15 minutes while running; HR meeting reminders run daily at 09:00 Asia/Kolkata. Candidate interview invitations require HR approval and at least 30 days’ notice.</p>
    </section>}
    {loading ? <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-label="Loading dashboard">{[1,2,3,4].map((n)=><div key={n} className="h-24 animate-pulse rounded-2xl border border-white/10 bg-slate-900/70" />)}</div> : error ? <p role="alert" className="rounded-xl border border-rose-400/20 bg-rose-500/10 p-4 text-sm text-rose-200">{error}</p> : <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">{cards.map(([label,value])=><article key={String(label)} className="rounded-2xl border border-white/10 bg-slate-900/70 p-5"><p className="text-sm text-slate-400">{label}</p><p className="mt-2 text-2xl font-semibold text-white">{String(value)}</p></article>)}</div>}
    <section className="space-y-4 rounded-2xl border border-white/10 bg-slate-900/70 p-5">
      <div className="flex flex-wrap items-center justify-between gap-3"><div><h2 className="font-semibold text-white">Applicant tracking</h2><p className="mt-1 text-sm text-slate-400">Applications by source, role, and day from connected intake records.</p></div><button type="button" onClick={() => void syncApplicantSources()} disabled={syncing} className="rounded-xl bg-indigo-500 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">{syncing ? "Syncing…" : "Sync now"}</button></div>
      {syncNotice && <p role="status" className="text-sm text-slate-300">{syncNotice}</p>}
      {!applicantStats?.has_data ? <p className="rounded-xl border border-white/10 bg-slate-950/50 p-4 text-sm text-slate-400">No data yet. Configure a connector or import an authorized applicant export.</p> : <div className="grid gap-5 xl:grid-cols-3">
        <article className="rounded-xl border border-white/10 bg-slate-950/40 p-4"><h3 className="text-sm font-medium text-white">Applicants by source</h3><div className="mt-4 space-y-3">{applicantStats.per_source.map((item) => <div key={item.source}><div className="mb-1 flex justify-between text-xs text-slate-300"><span>{item.label}</span><span>{item.count}</span></div><div className="h-2 rounded-full bg-white/10"><div className="h-full rounded-full bg-indigo-400" style={{ width: `${Math.max(4, item.count / maxSource * 100)}%` }} /></div></div>)}</div></article>
        <article className="rounded-xl border border-white/10 bg-slate-950/40 p-4"><h3 className="text-sm font-medium text-white">Applicants by role</h3><div className="mt-3 overflow-x-auto"><table className="w-full text-left text-sm"><thead className="text-xs text-slate-500"><tr><th className="py-2">Role</th><th className="py-2 text-right">Applicants</th></tr></thead><tbody>{applicantStats.per_role.map((item) => <tr key={item.role} className="border-t border-white/5 text-slate-200"><td className="py-2">{item.role}</td><td className="py-2 text-right">{item.count}</td></tr>)}</tbody></table></div><p className="mt-3 text-xs text-slate-400">Shortlisted {applicantStats.shortlisted} · Hired {applicantStats.hired}</p></article>
        <article className="rounded-xl border border-white/10 bg-slate-950/40 p-4"><h3 className="text-sm font-medium text-white">Application trend</h3><svg viewBox="0 0 300 120" role="img" aria-label="Applicant trend by day" className="mt-3 h-28 w-full"><polyline fill="none" stroke="#818cf8" strokeWidth="3" points={applicantStats.per_day.map((item, index) => `${applicantStats.per_day.length <= 1 ? 150 : 12 + index * 276 / (applicantStats.per_day.length - 1)},${108 - item.count / maxDaily * 90}`).join(" ")} />{applicantStats.per_day.map((item, index) => <circle key={item.date} cx={applicantStats.per_day.length <= 1 ? 150 : 12 + index * 276 / (applicantStats.per_day.length - 1)} cy={108 - item.count / maxDaily * 90} r="3" fill="#a5b4fc" />)}</svg><p className="text-xs text-slate-500">{applicantStats.per_day[0]?.date || ""}{applicantStats.per_day.length > 1 ? ` – ${applicantStats.per_day[applicantStats.per_day.length - 1].date}` : ""}</p></article>
      </div>}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{sourceConnectors.map((connector) => <div key={connector.source} className="rounded-xl border border-white/10 bg-slate-950/40 p-3"><p className="text-sm font-medium text-white">{connector.demo ? "Demo data" : connector.label}</p><p className="mt-1 text-xs capitalize text-slate-400">{connector.status.replace("_", " ")}{!connector.configured ? " · No data yet" : ""}</p><p className="mt-1 text-xs text-slate-500">Last sync: {connector.last_sync_at ? new Date(connector.last_sync_at).toLocaleString() : "Never"}</p></div>)}</div>
    </section>
    <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_350px]"><section className="min-w-0 overflow-hidden rounded-2xl border border-white/10 bg-slate-900/40"><AIExecutiveHome /></section><aside className="rounded-2xl border border-white/10 bg-slate-900/70 p-5"><h2 className="font-semibold text-white">Live activity</h2>{loading ? <div className="mt-4 h-24 animate-pulse rounded-xl bg-white/5" /> : error ? <p className="mt-3 text-sm text-slate-400">Activity feed unavailable.</p> : feed.length === 0 ? <p className="mt-3 text-sm text-slate-400">No activity events were returned by the backend.</p> : <ol className="mt-4 space-y-4">{feed.map((item,index)=><li key={`${item.timestamp || "event"}-${index}`} className="border-l border-indigo-400/40 pl-3"><p className="text-sm text-slate-200">{item.message || item.description || item.type || "Workflow event"}</p>{item.timestamp && <time className="text-xs text-slate-500">{new Date(item.timestamp).toLocaleString()}</time>}</li>)}</ol>}<Link href="/approvals" className="mt-5 inline-block text-sm text-indigo-300">Open approvals →</Link></aside></div>
  </main></AppShell>;
}
