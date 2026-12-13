'use client';

import { useState, useEffect } from 'react';
import { motion } from 'framer-motion';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

interface Job {
  job_id: string;
  title: string;
  slug: string;
  description: string;
  location: string;
  work_mode: string;
  required_skills: string[];
  minimum_cgpa: number;
  education: string;
  experience: string;
  headcount: number;
}

export default function CareersPage() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [selectedJob, setSelectedJob] = useState<Job | null>(null);
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [resume, setResume] = useState<File | null>(null);
  const [consent, setConsent] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    fetch(`${API_BASE_URL}/api/careers/jobs`)
      .then(r => r.json())
      .then(data => setJobs(data.jobs || []))
      .catch(() => setError('Failed to load jobs'));
  }, []);

  const handleApply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedJob || !resume || !consent) return;

    setSubmitting(true);
    setError('');
    setMessage('');

    const formData = new FormData();
    formData.append('name', name);
    formData.append('email', email);
    formData.append('job_slug', selectedJob.slug);
    formData.append('resume', resume);
    formData.append('consent', String(consent));

    try {
      const res = await fetch(`${API_BASE_URL}/api/careers/apply`, {
        method: 'POST',
        body: formData,
      });
      const data = await res.json();
      if (res.ok) {
        setMessage(data.message || 'Application submitted!');
        setName('');
        setEmail('');
        setResume(null);
        setConsent(false);
        setSelectedJob(null);
      } else {
        setError(data.detail || 'Application failed');
      }
    } catch {
      setError('Network error. Please try again.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-950 text-white">
      <div className="mx-auto max-w-5xl px-6 py-12">
        <h1 className="text-4xl font-bold bg-gradient-to-r from-indigo-400 to-pink-400 bg-clip-text text-transparent">
          Careers at RecruitAI
        </h1>
        <p className="mt-2 text-slate-400">Join our team — apply below</p>

        {error && <div className="mt-4 rounded-lg bg-red-500/10 p-3 text-red-400">{error}</div>}
        {message && <div className="mt-4 rounded-lg bg-emerald-500/10 p-3 text-emerald-400">{message}</div>}

        <div className="mt-8 grid gap-6 md:grid-cols-2">
          {jobs.map(job => (
            <motion.div
              key={job.job_id}
              whileHover={{ scale: 1.02 }}
              className="rounded-2xl border border-white/10 bg-slate-900/40 p-6"
            >
              <h2 className="text-xl font-semibold">{job.title}</h2>
              <p className="mt-1 text-sm text-slate-400">{job.location} · {job.work_mode}</p>
              <p className="mt-3 text-sm text-slate-300">{job.description}</p>
              <div className="mt-3 flex flex-wrap gap-2">
                {job.required_skills.map(s => (
                  <span key={s} className="rounded-full bg-indigo-500/20 px-3 py-1 text-xs text-indigo-300">{s}</span>
                ))}
              </div>
              <p className="mt-3 text-xs text-slate-500">
                {job.experience} experience · CGPA ≥ {job.minimum_cgpa} · {job.education}
              </p>
              <button
                onClick={() => setSelectedJob(job)}
                className="mt-4 rounded-xl bg-gradient-to-r from-indigo-500 to-purple-500 px-4 py-2 text-sm font-medium"
              >
                Apply Now
              </button>
            </motion.div>
          ))}
        </div>

        {selectedJob && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm">
            <div className="w-full max-w-md rounded-2xl border border-white/10 bg-slate-900 p-6">
              <h2 className="text-xl font-semibold">Apply for {selectedJob.title}</h2>
              <form onSubmit={handleApply} className="mt-4 space-y-4">
                <input
                  type="text"
                  value={name}
                  onChange={e => setName(e.target.value)}
                  placeholder="Full name"
                  required
                  className="w-full rounded-xl border border-white/10 bg-slate-800/50 px-4 py-2 text-white"
                />
                <input
                  type="email"
                  value={email}
                  onChange={e => setEmail(e.target.value)}
                  placeholder="Email"
                  required
                  className="w-full rounded-xl border border-white/10 bg-slate-800/50 px-4 py-2 text-white"
                />
                <input
                  type="file"
                  accept=".pdf,.docx"
                  onChange={e => setResume(e.target.files?.[0] || null)}
                  required
                  className="w-full text-sm text-slate-400"
                />
                <label className="flex items-center gap-2 text-sm text-slate-300">
                  <input type="checkbox" checked={consent} onChange={e => setConsent(e.target.checked)} />
                  I consent to AI screening of my resume
                </label>
                <div className="flex gap-3">
                  <button
                    type="button"
                    onClick={() => setSelectedJob(null)}
                    className="flex-1 rounded-xl border border-white/10 px-4 py-2 text-sm"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={submitting || !consent}
                    className="flex-1 rounded-xl bg-gradient-to-r from-indigo-500 to-purple-500 px-4 py-2 text-sm font-medium disabled:opacity-50"
                  >
                    {submitting ? 'Submitting...' : 'Submit'}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
