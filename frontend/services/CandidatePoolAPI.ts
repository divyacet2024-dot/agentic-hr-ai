/** Thin authenticated client for persisted candidate-pool workflows. */
import { authenticatedFetch, getValidAccessToken } from "./authenticatedFetch";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export type HiringRequirementInput = {
  job_role?: string;
  job_description?: string;
  is_public?: boolean;
  required_skills?: string[];
  minimum_experience_years?: number;
  location?: string;
  education?: string;
  minimum_cgpa?: number;
  requested_count?: number;
  hiring_manager_id?: string;
  report_recipients?: string[];
  interview_question_count?: number;
  timezone?: string;
  working_hours_start?: string;
  working_hours_end?: string;
};

export type HiringRequirement = HiringRequirementInput & {
  requirement_id: string;
  status: string;
  created_at?: string;
};

export type InterviewQuestion = {
  question_id: string;
  category: "skill" | "experience";
  skill: string;
  question: string;
  difficulty: "beginner" | "intermediate" | "advanced";
  time_limit_seconds: number;
};

export type InterviewRecord = {
  interview_id: string;
  requirement_id: string;
  candidate_profile_id: string;
  candidate_name?: string | null;
  job_title?: string | null;
  status: string;
  consent_status: string;
  scheduled_at: string;
  meeting_link?: string | null;
  question_count: number;
  questions: InterviewQuestion[];
  answers?: Array<Record<string, unknown>>;
  report?: {
    summary?: string;
    overall_score?: number;
    scores?: Record<string, { score?: number; evidence_quote?: string }>;
    inconsistencies?: Array<{ claim?: string; issue?: string; severity?: string }>;
    rubric_scores?: Record<string, number>;
    concerns?: string[];
    recommendation?: string;
    disclaimer?: string;
    human_review_required?: boolean;
    recommendation_status?: string;
  };
  hr_decision?: "pending" | "approved" | "rejected" | "another_round" | null;
};

export type EvaluationDecision = "approve" | "reject" | "another_round";

export type HRUser = {
  user_id: string;
  email: string;
  name: string;
  role: "admin" | "hr_manager" | "recruiter";
  is_active?: boolean;
};

export type Candidate = {
  candidate_id: string;
  name?: string | null;
  skills: string[];
  education: string[];
  projects?: string[];
  experience: string[];
  cgpa?: number | null;
  location?: string | null;
  source?: string | null;
  score?: number | null;
  rank?: number | null;
  explanation?: string | null;
  remarks?: string | null;
  matched_skills?: string[];
  missing_skills?: string[];
  shortlisted?: boolean;
  recruitment_status?: RecruitmentStatus | null;
  email?: string | null;
  phone?: string | null;
  extraction_status?: string | null;
  profile_status?: string | null;
};

export type RecruitmentStatus =
  | "shortlisted"
  | "waiting_list"
  | "interview_pending"
  | "interview_scheduled"
  | "interviewed"
  | "selected"
  | "rejected"
  | "withdrawn";

export type ShortlistEntry = {
  shortlist_id: string;
  requirement_id: string;
  candidate_profile_id: string;
  status: string;
  candidate: Candidate;
};

export type RecruitmentEntry = {
  recruitment_id: string;
  requirement_id: string;
  candidate_profile_id: string;
  status: RecruitmentStatus;
  scheduled_at?: string | null;
  interview_notes?: string | null;
  decision_note?: string | null;
  candidate: Candidate;
};

export type ExistingResumeImportResult = {
  total_files: number;
  processed: number;
  created: number;
  updated: number;
  duplicates: number;
  failed: number;
};

export type CandidateApplication = {
  application_id: string;
  requirement_id?: string | null;
  candidate_profile_id?: string | null;
  applicant_name?: string | null;
  applicant_email?: string | null;
  source: string;
  consent_for_ai: boolean;
  status: string;
  match_score?: number | null;
  match_details?: {
    eligible?: boolean;
    matched_skills?: string[];
    missing_skills?: string[];
    explanation?: string;
  };
  error_code?: string | null;
  created_at?: string;
};

export type CareerJob = {
  job_id: string;
  title: string;
  description: string;
  required_skills: string[];
  headcount: number;
  location?: string | null;
  minimum_experience_years?: number | null;
};

export class CandidatePoolApiError extends Error {
  constructor(public readonly status: number, public readonly code: string, message: string) {
    super(message);
    this.name = "CandidatePoolApiError";
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (!(typeof FormData !== "undefined" && options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await authenticatedFetch(`${API_BASE_URL}${path}`, { ...options, headers });
  if (response.ok) return response.json() as Promise<T>;

  let code = "request_failed";
  try {
    const body = await response.json();
    code = body?.detail?.code || body?.code || code;
  } catch {
    // Keep backend response bodies out of browser logs and UI state.
  }
  const message = response.status === 401 ? "Please sign in to continue."
    : response.status === 403 ? "You do not have permission for this action."
    : "The request could not be completed.";
  throw new CandidatePoolApiError(response.status, code, message);
}

export const candidatePoolApi = {
  listRequirements: async () => {
    const result = await request<{ requirements: HiringRequirement[] }>("/api/candidate-profiles/requirements");
    return result.requirements;
  },
  bulkUpload: async (
    files: File[],
    requirementId?: string,
    onProgress?: (percent: number) => void
  ): Promise<{ queued: number; duplicates: number; failed: number }> => {
    const body = new FormData();
    files.forEach((file) => body.append("files", file));
    if (requirementId) body.append("requirement_id", requirementId);
    const token = await getValidAccessToken();
    if (!token) throw new CandidatePoolApiError(401, "unauthorized", "Please sign in to continue.");
    const result = await new Promise<{
      total_uploaded: number;
      files: Array<{ original_name?: string; application_id?: string; status: string; duplicate?: boolean; error_code?: string }>;
    }>((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${API_BASE_URL}/api/upload-resumes`);
      if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);
      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable) onProgress?.(Math.round((event.loaded / event.total) * 100));
      };
      xhr.onload = () => {
        if (xhr.status < 200 || xhr.status >= 300) {
          reject(new Error(`Resume upload failed with status ${xhr.status}${xhr.statusText ? `: ${xhr.statusText}` : ""}.`));
          return;
        }
        try {
          resolve(JSON.parse(xhr.responseText) as {
            total_uploaded: number;
            files: Array<{ original_name?: string; application_id?: string; status: string; duplicate?: boolean; error_code?: string }>;
          });
        } catch {
          reject(new Error("Resume upload succeeded, but the server returned an invalid response."));
        }
      };
      xhr.onerror = () => reject(new Error("Resume upload failed because of a network error."));
      xhr.onabort = () => reject(new Error("Resume upload was canceled."));
      xhr.send(body);
    });
    return {
      queued: result.files.filter((item) => item.status === "queued" && !item.duplicate).length,
      duplicates: result.files.filter((item) => item.duplicate).length,
      failed: result.files.filter((item) => item.status === "failed").length,
    };
  },
  listApplications: async (requirementId?: string) => {
    const query = requirementId ? `?requirement_id=${encodeURIComponent(requirementId)}` : "";
    const result = await request<{ applications: CandidateApplication[] }>(`/api/candidate-profiles/applications${query}`);
    return result.applications;
  },
  screenApplicants: (requirementId: string) => request<{
    requirement_id: string;
    headcount: number;
    qualified_job_applicants: number;
    wider_pool_searched: boolean;
    ranked_candidates: Array<Candidate & { screening_scope: "job_applicant" | "wider_talent_pool" }>;
  }>(`/api/candidate-profiles/requirements/${encodeURIComponent(requirementId)}/screen`, { method: "POST" }),
  pollCareersMailbox: () => request<{ inspected: number; handled: number; failed: number }>(
    "/api/candidate-profiles/careers-mailbox/poll", { method: "POST" }
  ),
  importExistingResumes: () => request<ExistingResumeImportResult>("/api/candidate-profiles/import-existing-resumes", {
    method: "POST",
  }),
  createRequirement: async (requirement: HiringRequirementInput) => {
    const result = await request<{ requirement: HiringRequirement }>("/api/candidate-profiles/requirements", {
      method: "POST", body: JSON.stringify(requirement),
    });
    return result.requirement;
  },
  getRequirement: async (requirementId: string) => {
    const result = await request<{ requirement: HiringRequirement }>(
      `/api/candidate-profiles/requirements/${encodeURIComponent(requirementId)}`
    );
    return result.requirement;
  },
  updateInterviewSettings: async (requirementId: string, settings: HiringRequirementInput) => {
    const result = await request<{ requirement: HiringRequirement }>(
      `/api/candidate-profiles/requirements/${encodeURIComponent(requirementId)}/interview-settings`,
      { method: "PUT", body: JSON.stringify(settings) }
    );
    return result.requirement;
  },
  listHRUsers: async () => {
    const result = await request<{ users: HRUser[] }>("/api/auth/users");
    return result.users.filter((item) => item.is_active !== false && (item.role === "admin" || item.role === "hr_manager"));
  },
  search: (requirement_id: string) => request<{ total_candidates: number; ranked_candidates: Candidate[] }>(
    "/api/candidate-profiles/search", { method: "POST", body: JSON.stringify({ requirement_id }) }
  ),
  getCandidate: async (candidateId: string) => {
    const result = await request<{ candidate: Candidate }>(`/api/candidate-profiles/${encodeURIComponent(candidateId)}`);
    return result.candidate;
  },
  addShortlist: async (requirementId: string, candidateId: string, decision_note?: string) => {
    const result = await request<{ shortlist: ShortlistEntry }>("/api/candidate-profiles/shortlists", {
      method: "POST", body: JSON.stringify({ requirement_id: requirementId, candidate_profile_id: candidateId, decision_note }),
    });
    return result.shortlist;
  },
  removeShortlist: async (requirementId: string, candidateId: string) => {
    const result = await request<{ shortlist: ShortlistEntry }>(
      `/api/candidate-profiles/shortlists/${encodeURIComponent(requirementId)}/${encodeURIComponent(candidateId)}`,
      { method: "DELETE" }
    );
    return result.shortlist;
  },
  getShortlist: (requirementId: string) => request<{ requirement_id: string; shortlist: ShortlistEntry[] }>(
    `/api/candidate-profiles/requirements/${encodeURIComponent(requirementId)}/shortlist`
  ),
  addRecruitment: async (requirementId: string, candidateId: string) => {
    const result = await request<{ recruitment: RecruitmentEntry }>("/api/candidate-recruitment", {
      method: "POST", body: JSON.stringify({ requirement_id: requirementId, candidate_profile_id: candidateId }),
    });
    return result.recruitment;
  },
  getPipeline: (requirementId: string, status?: RecruitmentStatus | "waiting_list") => request<{ requirement_id: string; candidates: RecruitmentEntry[] }>(
    `/api/candidate-recruitment/requirements/${encodeURIComponent(requirementId)}${status ? `?status=${encodeURIComponent(status)}` : ""}`
  ),
  getInterviews: (requirementId: string) => request<{ interviews: InterviewRecord[] }>(
    `/api/interviews/requirements/${encodeURIComponent(requirementId)}`
  ),
  getInterview: (interviewId: string) => request<InterviewRecord>(
    `/api/interviews/${encodeURIComponent(interviewId)}`
  ),
  decideInterviewEvaluation: (interviewId: string, decision: EvaluationDecision) =>
    request<InterviewRecord>(`/api/interviews/${encodeURIComponent(interviewId)}/evaluation-decision`, {
      method: "POST",
      body: JSON.stringify({ decision }),
    }),
  downloadInterviewReport: async (interviewId: string) => {
    const response = await authenticatedFetch(`${API_BASE_URL}/api/interviews/${encodeURIComponent(interviewId)}/report.pdf`);
    if (!response.ok) {
      let code = "request_failed";
      try {
        const body = await response.json();
        code = body?.detail?.code || body?.code || code;
      } catch {
        // Keep backend response bodies out of browser logs and UI state.
      }
      const message = response.status === 401 ? "Please sign in to continue."
        : response.status === 403 ? "You do not have permission for this action."
        : "The request could not be completed.";
      throw new CandidatePoolApiError(response.status, code, message);
    }
    return response.blob();
  },
  createInterview: (payload: {
    requirement_id: string;
    candidate_profile_id: string;
    scheduled_at: string;
    question_count?: number;
  }) => request<InterviewRecord>("/api/interviews", {
    method: "POST",
    body: JSON.stringify(payload),
  }),
  updateInterviewQuestions: (interviewId: string, questions: InterviewQuestion[]) =>
    request<InterviewRecord>(`/api/interviews/${encodeURIComponent(interviewId)}/questions`, {
      method: "PUT",
      body: JSON.stringify({ questions }),
    }),
  approveInterview: (interviewId: string) =>
    request<{ interview: InterviewRecord; consent_email: string }>(
      `/api/interviews/${encodeURIComponent(interviewId)}/approve`,
      { method: "POST" }
    ),
  googleCalendarAuthorizationUrl: async () => {
    const result = await request<{ url: string }>("/api/interviews/calendar/google/authorization-url");
    return result.url;
  },
  moveInterviewPending: (id: string) => transition(id, "interview-pending"),
  scheduleInterview: (id: string, scheduled_at: string) => transition(id, "schedule", { scheduled_at }),
  completeInterview: (id: string, interview_notes?: string) => transition(id, "complete", { interview_notes }),
  selectCandidate: (id: string, decision_note?: string) => transition(id, "select", { decision_note }),
  rejectCandidate: (id: string, decision_note?: string) => transition(id, "reject", { decision_note }),
  withdrawCandidate: (id: string) => transition(id, "withdraw"),
};

export const careersApi = {
  listOpenJobs: async () => {
    const result = await request<{ jobs: CareerJob[] }>("/api/careers/jobs", { headers: {} });
    return result.jobs;
  },
  submitApplication: (jobId: string, name: string, email: string, resume: File, consentForAI: boolean) => {
    const body = new FormData();
    body.append("job_id", jobId);
    body.append("name", name);
    body.append("email", email);
    body.append("resume", resume);
    body.append("consent_for_ai", String(consentForAI));
    return request<{ application_id: string; status: string; duplicate: boolean }>(
      "/api/careers/applications", { method: "POST", body, headers: {} }
    );
  },
};

async function transition(id: string, action: string, body?: Record<string, string | undefined>) {
  const result = await request<{ recruitment: RecruitmentEntry }>(
    `/api/candidate-recruitment/${encodeURIComponent(id)}/${action}`,
    { method: "POST", body: body ? JSON.stringify(body) : undefined }
  );
  return result.recruitment;
}
