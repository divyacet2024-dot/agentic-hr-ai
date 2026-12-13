/**
 * RecruitmentAPI.ts
 * Frontend client for the backend recruitment APIs.
 *
 * Reuses the existing API_BASE_URL convention.
 * All methods return real data from the backend or throw/return errors.
 */

import { authenticatedFetch } from "./authenticatedFetch";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export interface RecruitmentRequirements {
  job_role: string;
  required_skills: string[];
  minimum_cgpa?: number;
  education?: string;
  location?: string;
  experience?: string;
}

export interface CandidateResult {
  candidate_name: string;
  name?: string;
  score: number;
  final_match_score?: number;
  email?: string;
  phone?: string;
  education?: string;
  experience?: string;
  skills?: string[];
  matched_skills?: string[];
  missing_skills?: string[];
  explanation?: any;
  location?: string;
  projects?: any[];
}

export interface RecruitmentResponse {
  status: string;
  total_resumes: number;
  eligible_candidates: number;
  ranked_candidates: CandidateResult[];
}

export interface ScheduleRequest {
  candidate_emails: string[];
  interview_date: string;
  interview_time: string;
  meeting_link: string;
  job_title: string;
}

export interface VoiceCallRequest {
  phone_number: string;
  candidate_name: string;
  job_title: string;
  interview_date: string;
}

class RecruitmentAPI {
  private getHeaders(): HeadersInit {
    return { "Content-Type": "application/json" };
  }

  async searchCandidates(requirements: RecruitmentRequirements): Promise<RecruitmentResponse> {
    const response = await authenticatedFetch(`${API_BASE_URL}/api/recruit`, {
      method: "POST",
      headers: this.getHeaders(),
      body: JSON.stringify({
        job_role: requirements.job_role,
        required_skills: requirements.required_skills,
        minimum_cgpa: requirements.minimum_cgpa ?? 0.0,
        education: requirements.education ?? "",
        location: requirements.location ?? "",
        experience: requirements.experience ?? "",
      }),
    });

    if (!response.ok) {
      const error = await response.text();
      throw new Error(`Recruitment search failed (${response.status}): ${error}`);
    }

    return response.json();
  }

  async startStreamingWorkflow(requirements: RecruitmentRequirements): Promise<Response> {
    const response = await authenticatedFetch(`${API_BASE_URL}/api/recruit/stream`, {
      method: "POST",
      headers: this.getHeaders(),
      body: JSON.stringify({
        job_role: requirements.job_role,
        required_skills: requirements.required_skills,
        minimum_cgpa: requirements.minimum_cgpa ?? 0.0,
        education: requirements.education ?? "",
        location: requirements.location ?? "",
        experience: requirements.experience ?? "",
        action: "initial",
      }),
    });

    if (!response.ok) {
      const error = await response.text();
      throw new Error(`Workflow start failed (${response.status}): ${error}`);
    }

    return response;
  }

  async confirmWorkflow(payload: {
    candidate_emails?: string[];
    candidate_phones?: { name: string; phone: string }[];
    interview_date?: string;
    interview_time?: string;
    meeting_link?: string;
    job_title?: string;
  }): Promise<Response> {
    const response = await authenticatedFetch(`${API_BASE_URL}/api/recruit/stream`, {
      method: "POST",
      headers: this.getHeaders(),
      body: JSON.stringify({
        ...payload,
        action: "confirm",
      }),
    });

    if (!response.ok) {
      const error = await response.text();
      throw new Error(`Workflow confirmation failed (${response.status}): ${error}`);
    }

    return response;
  }

  async scheduleInterviews(request: ScheduleRequest): Promise<any> {
    const response = await authenticatedFetch(`${API_BASE_URL}/api/schedule-interviews`, {
      method: "POST",
      headers: this.getHeaders(),
      body: JSON.stringify(request),
    });

    if (!response.ok) {
      const error = await response.text();
      throw new Error(`Interview scheduling failed (${response.status}): ${error}`);
    }

    return response.json();
  }

  async triggerVoiceCall(request: VoiceCallRequest): Promise<any> {
    const response = await authenticatedFetch(`${API_BASE_URL}/api/trigger-voice-call`, {
      method: "POST",
      headers: this.getHeaders(),
      body: JSON.stringify(request),
    });

    if (!response.ok) {
      const error = await response.text();
      throw new Error(`Voice call failed (${response.status}): ${error}`);
    }

    return response.json();
  }

  async exportExcel(candidates: any[]): Promise<Blob> {
    const response = await authenticatedFetch(`${API_BASE_URL}/api/export-excel`, {
      method: "POST",
      headers: this.getHeaders(),
      body: JSON.stringify(candidates),
    });

    if (!response.ok) {
      throw new Error(`Excel export failed (${response.status})`);
    }

    return response.blob();
  }
}

export const recruitmentAPI = new RecruitmentAPI();
