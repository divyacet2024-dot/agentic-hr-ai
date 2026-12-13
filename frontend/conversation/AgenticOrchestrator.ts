/**
 * AgenticOrchestrator.ts
 * The agentic decision loop for the HR assistant.
 *
 * Pipeline:
 *   USER INPUT
 *     ↓
 *   UPDATE MEMORY (add message, detect follow-ups)
 *     ↓
 *   DETECT INTENT (existing IntentDetector)
 *     ↓
 *   RESOLVE FOLLOW-UP (modify existing context without restarting)
 *     ↓
 *   CHECK REQUIRED INFORMATION
 *     ↓
 *   DECIDE NEXT ACTION
 *     ↓
 *   EXECUTE TOOL / WORKFLOW (if needed)
 *     ↓
 *   OBSERVE RESULT
 *     ↓
 *   UPDATE MEMORY
 *     ↓
 *   RESPOND
 *     ↓
 *   WAIT FOR NEXT USER TURN
 */

import { IntentType, detectIntent } from "./IntentDetector";
import { extractEntities, HiringEntities } from "./EntityExtractor";
import { generateResponse, ConversationResponse } from "./ResponseGenerator";
import { getQuestionForField, MissingFieldResult } from "./MissingFieldDetector";
import { resolveFollowUp, FollowUpResult } from "./FollowUpResolver";
import { agentMemory, AgentMemoryState, RecruitmentContext } from "./AgentMemory";
import { recruitmentAPI, RecruitmentRequirements } from "../services/RecruitmentAPI";

const REQUIRED_RECRUITMENT_FIELDS: (keyof RecruitmentContext)[] = [
  "role",
  "skills",
];

function getRecruitmentMissingFields(
  recruitment: RecruitmentContext
): MissingFieldResult {
  const missingFields = REQUIRED_RECRUITMENT_FIELDS.filter((field) => {
    const value = recruitment[field];
    return Array.isArray(value)
      ? value.length === 0
      : value === null || value === undefined || value === "";
  });
  const nextField = missingFields[0] ?? null;

  return {
    missingFields,
    nextField,
    nextQuestion: nextField ? getQuestionForField(nextField) : null,
  };
}

export interface AgenticTurn {
  text: string;
  intent: IntentType;
  isWorkflow: boolean;
  isComplete: boolean;
  nextField: string | null;
  usedFallback: boolean;
  error?: boolean;
  metadata?: {
    toolUsed?: string;
    candidatesReturned?: number;
  };
}

export class AgenticOrchestrator {
  private isProcessing = false;
  private userName: string | null = null;

  setUserName(name: string | null): void {
    this.userName = name || null;
    agentMemory.setUser(null, this.userName);
  }

  getUserName(): string | null {
    return this.userName;
  }

  async process(message: string): Promise<AgenticTurn> {
    if (this.isProcessing) {
      return {
        text: "I'm thinking about your previous message. Please wait a moment.",
        intent: IntentType.UNKNOWN,
        isWorkflow: false,
        isComplete: false,
        nextField: null,
        usedFallback: true,
      };
    }

    this.isProcessing = true;

    try {
      // 1. Detect intent
      let intent = detectIntent(message);
      console.log("[AgenticOrchestrator] Detected intent:", intent, "for:", message);

      // 2. Get current context
      const recruitment = agentMemory.getRecruitment();
      const followUp = resolveFollowUp(message, recruitment, intent);

      // 3. If this is a follow-up to an existing recruitment, update context
      if (followUp.isFollowUp) {
        console.log("[AgenticOrchestrator] Follow-up detected, updates:", followUp.updates);
        agentMemory.updateRecruitment(followUp.updates);

        if (followUp.candidateLimit !== null) {
          agentMemory.getRecruitment(); // ensure refreshed
          const updated = agentMemory.getRecruitment();
          agentMemory.updateRecruitment({ candidateLimit: followUp.candidateLimit });
        }

        // After a follow-up update, if we have enough info, continue with the existing task
        const updatedRecruitment = agentMemory.getRecruitment();
        // A role and one skill are enough to search; remaining details are
        // optional filters and should not block an explicit hiring task.
        const criticalFieldsMissing =
          !updatedRecruitment.role ||
          updatedRecruitment.skills.length === 0;
        if (criticalFieldsMissing) {
          // Stay in RECRUIT flow — the RECRUIT switch case below will ask for
          // the missing field via buildAcknowledgeAndAsk / buildIncompleteRecruitReply.
        } else if (this.isRecruitmentComplete(updatedRecruitment) || followUp.searchCommand) {
          intent = IntentType.SEARCH_CANDIDATE;
        } else if (Object.keys(followUp.updates).length > 0) {
          intent = IntentType.RECRUIT;
        }
      }

      // 4. Extract entities from current message
      const entities = extractEntities(message);

      // 6. Update memory with extracted entities (non-null only)
      const memoryUpdates: Partial<RecruitmentContext> = {};
      if (entities.role) memoryUpdates.role = entities.role;
      if (entities.openings) memoryUpdates.openings = entities.openings;
      if (entities.location) memoryUpdates.location = entities.location;
      if (entities.experience) memoryUpdates.experience = entities.experience;
      if (entities.cgpa) memoryUpdates.cgpa = entities.cgpa;
      if (entities.workMode) memoryUpdates.workMode = entities.workMode;
      if (entities.education) memoryUpdates.education = entities.education;
      if (entities.skills.length > 0) memoryUpdates.skills = entities.skills;

      agentMemory.updateRecruitment(memoryUpdates);

      // 7. Re-fetch updated recruitment context
      const currentRecruitment = agentMemory.getRecruitment();
      const missingFields = getRecruitmentMissingFields(currentRecruitment);
      // Keep this Boolean distinct from the class predicate below.  The
      // predicate is used throughout this turn to evaluate refreshed context.
      const recruitmentIsComplete = missingFields.missingFields.length === 0;

      // 7. Add user message to conversation history
      agentMemory.addMessage("user", message, { intent });

      // 8. Decision: what action to take?
      let responseText = "";
      let isWorkflow = false;
      let metadata: AgenticTurn["metadata"] = {};

      switch (intent) {
        case IntentType.GREETING:
          responseText = await this.handleConversation(message);
          break;

        case IntentType.RECRUIT:
          // Search as soon as the role and at least one skill are known.
          if (this.isRecruitmentComplete(currentRecruitment)) {
            responseText = await this.executeSearch(currentRecruitment);
            isWorkflow = true;
            metadata.toolUsed = "recruitment_search";
          } else if (Object.keys(followUp.updates).length > 0 && !this.isRecruitmentComplete(currentRecruitment)) {
            // Continue collecting only when a required search field is missing.
            const captured = this.formatRecruitmentBrief(currentRecruitment);
            const nextQ = missingFields.nextQuestion || "What else would you like to add?";
            responseText = `Got it. Here is what I have so far:\n${captured}\n${nextQ}`;
            isWorkflow = true;
          } else if (Object.keys(memoryUpdates).length > 0) {
            // User provided some info, acknowledge and ask for more
            responseText = this.buildAcknowledgeAndAsk(currentRecruitment, missingFields);
            isWorkflow = true;
          } else {
            responseText = generateResponse(intent, currentRecruitment, missingFields).text;
            isWorkflow = true;
          }
          break;

        case IntentType.SEARCH_CANDIDATE:
          if (
            agentMemory.getSearchResults() !== null &&
            /\bhow many\b.*\b(candidates?|resumes?|profiles?|applicants?)\b/i.test(message)
          ) {
            const results = agentMemory.getSearchResults();
            responseText = results
              ? `I found ${results.totalFound} resume${results.totalFound === 1 ? "" : "s"}, and ${results.eligibleCandidates} candidate${results.eligibleCandidates === 1 ? " matches" : "s match"} the current criteria.`
              : "I don't have any search results to summarize yet.";
            isWorkflow = true;
          } else if (
            agentMemory.getSearchResults() !== null &&
            Object.keys(followUp.updates).length === 0
          ) {
            responseText = this.showExistingResults(currentRecruitment);
            isWorkflow = true;
            metadata.toolUsed = "show_existing_results";
          } else if (this.isRecruitmentComplete(currentRecruitment)) {
            // Execute new search only when all required fields are present
            responseText = await this.executeSearch(currentRecruitment);
            isWorkflow = true;
            metadata.toolUsed = "recruitment_search";
          } else {
            // Ask only for a role or skill needed to perform a search.
            const missingFields = getRecruitmentMissingFields(currentRecruitment);
            responseText = this.buildAcknowledgeAndAsk(currentRecruitment, missingFields);
            isWorkflow = true;
          }
          break;

        case IntentType.SHORTLIST:
          if (agentMemory.hasSearchResults()) {
            responseText = this.shortlistExisting();
            isWorkflow = true;
            metadata.toolUsed = "shortlist";
          } else {
            responseText = "I don't have any search results yet. Let me search for candidates first.";
            isWorkflow = true;
          }
          break;

        case IntentType.EXPLAIN_CANDIDATE:
          responseText = this.explainCandidate(message);
          isWorkflow = true;
          metadata.toolUsed = "explain_candidate";
          break;

        case IntentType.SCHEDULE_INTERVIEW:
          responseText = await this.scheduleInterview(message, currentRecruitment);
          isWorkflow = true;
          metadata.toolUsed = "schedule_interview";
          break;

        case IntentType.GENERATE_OFFER:
          responseText = "I can generate an offer letter for the selected candidate. Please confirm the candidate name and I will draft it.";
          isWorkflow = true;
          break;

        case IntentType.EXPORT_EXCEL:
          responseText = await this.exportResults();
          isWorkflow = true;
          metadata.toolUsed = "export_excel";
          break;

        case IntentType.VERIFY_DOCUMENT:
          responseText = "I will run a document verification / background check on the candidate's submitted documents.";
          isWorkflow = true;
          break;

        default:
          // If recruitment is active and intent is UNKNOWN, keep the
          // message inside the active recruitment workflow instead of
          // resetting to general conversation. This handles cases where
          // users give multi-field answers that the intent detector
          // cannot classify with standard keywords.
          if (agentMemory.isRecruitmentActive() && intent === IntentType.UNKNOWN) {
            // Use the same centralized check as the follow-up path so that
            // executeSearch() is only called when every backend-required field
            // has a genuine value from HR.
            if (this.isRecruitmentComplete(currentRecruitment)) {
              responseText = await this.executeSearch(currentRecruitment);
              isWorkflow = true;
              metadata.toolUsed = "recruitment_search";
            } else {
              const missingFields = getRecruitmentMissingFields(currentRecruitment);
              responseText = this.buildAcknowledgeAndAsk(currentRecruitment, missingFields);
              isWorkflow = true;
            }
          } else {
            // Normal conversation through Groq
            responseText = await this.handleConversation(message);
          }
          break;
      }

      // 9. Update memory with assistant response
      agentMemory.addMessage("assistant", responseText, {
        intent,
        isWorkflow,
        toolUsed: metadata.toolUsed,
      });

      if (
        isWorkflow &&
        intent !== IntentType.UNKNOWN &&
        agentMemory.getWorkflow().status !== "completed"
      ) {
        agentMemory.setWorkflow({
          currentStep: intent,
          status: "active",
          lastAction: intent,
        });
      }

      const result: AgenticTurn = {
        text: responseText,
        intent,
        isWorkflow,
        isComplete: recruitmentIsComplete,
        nextField: missingFields.nextField,
        usedFallback: false,
        metadata,
      };

      return result;
    } catch (error) {
      console.error("[AgenticOrchestrator] Error:", error);
      const errorMessage = error instanceof Error ? error.message : "Something went wrong.";
      agentMemory.addMessage("assistant", `I couldn't complete that action: ${errorMessage}`);
      return {
        text: `I couldn't complete that action: ${errorMessage}`,
        intent: IntentType.UNKNOWN,
        isWorkflow: false,
        isComplete: false,
        nextField: null,
        usedFallback: true,
        error: true,
      };
    } finally {
      this.isProcessing = false;
    }
  }

  private async executeSearch(recruitment: RecruitmentContext): Promise<string> {
    if (!recruitment.role || recruitment.skills.length === 0) {
      return "I need the role and at least one required skill before I can search. What should I look for?";
    }

    // Missing filters stay unset and are treated as optional by the API.
    const requirements: RecruitmentRequirements = {
      job_role: recruitment.role,
      required_skills: recruitment.skills,
      minimum_cgpa: recruitment.cgpa ? parseFloat(recruitment.cgpa) : undefined,
      education: recruitment.education || undefined,
      location: recruitment.location || undefined,
      experience: recruitment.experience || undefined,
    };

    try {
      agentMemory.setWorkflow({ status: "active", currentStep: "searching" });

      const result = await recruitmentAPI.searchCandidates(requirements);
      const candidates = result.ranked_candidates || [];
      const eligible = result.eligible_candidates || 0;
      const total = result.total_resumes || 0;

      agentMemory.setSearchResults({
        query: recruitment.openings
          ? `${recruitment.openings} ${recruitment.role}`
          : recruitment.role,
        candidates,
        totalFound: total,
        eligibleCandidates: eligible,
      });

      agentMemory.setWorkflow({ status: "completed", lastAction: "search" });

      const limit = recruitment.candidateLimit || candidates.length;
      const topN = Math.min(limit, candidates.length);
      const displayCandidates = candidates.slice(0, topN);

      const searchDescription = recruitment.openings
        ? `${recruitment.openings} ${recruitment.role}`
        : recruitment.role;
      let response = `Got it${this.userName ? `, ${this.userName}` : ""}. I searched for ${searchDescription}${recruitment.location ? ` in ${recruitment.location}` : ""}. `;
      response += `I found ${eligible} potential candidates out of ${total} resumes. `;

      if (candidates.length > 0) {
        response += `I ranked the strongest matches based on skills, experience, and overall fit.\n\n`;
        response += `Here are the top ${topN} candidates:\n`;

        displayCandidates.forEach((c, idx) => {
          const score = c.score ?? c.final_match_score ?? "N/A";
          response += `${idx + 1}. ${c.candidate_name || c.name || "Unknown"} — Score: ${score}\n`;
          if (c.explanation) {
            const summary = typeof c.explanation === "string" ? c.explanation : c.explanation.executive_summary || "";
            if (summary) {
              response += `   ${summary.substring(0, 120)}${summary.length > 120 ? "..." : ""}\n`;
            }
          }
        });
      } else {
        response += "Unfortunately, I couldn't find any candidates that match the criteria right now.";
      }

      return response;
    } catch (error) {
      console.error("[AgenticOrchestrator] Search failed:", error);
      return `I couldn't access the applicant portal right now. ${error instanceof Error ? error.message : "Please try again later."}`;
    }
  }

  private showExistingResults(recruitment: RecruitmentContext): string {
    const results = agentMemory.getSearchResults();
    if (!results) {
      return "I don't have any previous search results. Let me search for candidates first.";
    }
    if (results.candidates.length === 0) {
      return "The last search found no matching candidates. You can update the role, skills, or filters and I will search again.";
    }

    const limit = recruitment.candidateLimit || results.candidates.length;
    const topN = Math.min(limit, results.candidates.length);
    const candidates = results.candidates.slice(0, topN);

    let response = `Here are the top ${topN} candidates from my previous search:\n\n`;
    candidates.forEach((c, idx) => {
      const score = c.score ?? c.final_match_score ?? "N/A";
      response += `${idx + 1}. ${c.candidate_name || c.name || "Unknown"} — Score: ${score}\n`;
    });

    return response;
  }

  private shortlistExisting(): string {
    const results = agentMemory.getSearchResults();
    if (!results) {
      return "I don't have any search results to shortlist from.";
    }

    const eligible = results.eligibleCandidates;
    const total = results.totalFound;
    const candidates = results.candidates;

    let response = `I will shortlist the best-fit candidates from the search results and rank them by eligibility.\n\n`;
    response += `From ${total} resumes, ${eligible} candidates met the criteria.\n\n`;

    candidates.slice(0, 10).forEach((c, idx) => {
      const score = c.score ?? c.final_match_score ?? "N/A";
      response += `${idx + 1}. ${c.candidate_name || c.name || "Unknown"} — Score: ${score}\n`;
    });

    return response;
  }

  private explainCandidate(message: string): string {
    const candidateName = agentMemory.getCandidateContext().name;
    const results = agentMemory.getSearchResults();

    // Try to extract name from message
    const nameMatch = message.match(/\b([A-Z][a-z]+)\b/);
    const targetName = nameMatch ? nameMatch[1] : candidateName;

    if (!results || results.candidates.length === 0) {
      return "I don't have any search results to explain. Let me search for candidates first.";
    }

    const candidate = results.candidates.find(
      (c) => (c.candidate_name || c.name || "").toLowerCase().includes((targetName || "").toLowerCase())
    );

    if (!candidate) {
      return `I couldn't find a candidate named "${targetName}" in the current results. Try asking about one of the candidates I just showed you.`;
    }

    agentMemory.setCandidateContext({ name: candidate.candidate_name || candidate.name });

    const explanation = candidate.explanation;
    if (!explanation) {
      return `${candidate.candidate_name || candidate.name} was ranked based on their overall match score of ${candidate.score ?? "N/A"}. I don't have a detailed explanation available for this candidate.`;
    }

    let response = `${candidate.candidate_name || candidate.name} was ranked highest because:\n\n`;

    if (typeof explanation === "string") {
      response += explanation;
    } else {
      if (explanation.executive_summary) response += `${explanation.executive_summary}\n\n`;
      if (explanation.key_strengths && explanation.key_strengths.length > 0) {
        response += `Key strengths:\n`;
        explanation.key_strengths.forEach((s: string) => response += `- ${s}\n`);
        response += "\n";
      }
      if (explanation.skill_gaps && explanation.skill_gaps.length > 0) {
        response += `Skill gaps:\n`;
        explanation.skill_gaps.forEach((s: string) => response += `- ${s}\n`);
        response += "\n";
      }
      if (explanation.interview_questions && explanation.interview_questions.length > 0) {
        response += `Suggested interview questions:\n`;
        explanation.interview_questions.forEach((q: string) => response += `- ${q}\n`);
      }
    }

    return response;
  }

  private async scheduleInterview(message: string, recruitment: RecruitmentContext): Promise<string> {
    const results = agentMemory.getSearchResults();
    if (!results || results.candidates.length === 0) {
      return "I don't have any candidates to schedule interviews for. Let me search for candidates first.";
    }

    // Try to extract date/time from message
    const dateMatch = message.match(/\b(\d{1,2}[\/-]\d{1,2}[\/-]\d{2,4}|\d{4}[\/-]\d{1,2}[\/-]\d{1,2}|tomorrow|today|next week)\b/i);
    const timeMatch = message.match(/\b(\d{1,2}:\d{2}(?:\s*(?:AM|PM|am|pm))?)\b/i);

    const interviewDate = dateMatch ? dateMatch[1] : "2025-06-01";
    const interviewTime = timeMatch ? timeMatch[1] : "10:00";

    const emails = results.candidates.slice(0, 5).map((c) => c.email).filter(Boolean) as string[];
    const phones = results.candidates.slice(0, 5).map((c) => ({ name: c.candidate_name || c.name || "", phone: c.phone || "" }));

    if (emails.length === 0) {
      return "I found candidates but they don't have email addresses on file. I cannot schedule interviews without contact information.";
    }

    try {
      const jobTitle = recruitment.role || "Position";
      const response = await recruitmentAPI.scheduleInterviews({
        candidate_emails: emails,
        interview_date: interviewDate,
        interview_time: interviewTime,
        meeting_link: "https://meet.google.com/recruitai",
        job_title: jobTitle,
      });

      if (response.status === "skipped") {
        return `Interview scheduling was logged but emails could not be sent (SMTP not configured). ${emails.length} candidates would have been invited for ${interviewDate} at ${interviewTime}.`;
      }

      return `I've scheduled interviews for ${emails.length} candidates on ${interviewDate} at ${interviewTime} for the ${jobTitle} position. Interview invitations have been sent.`;
    } catch (error) {
      console.error("[AgenticOrchestrator] Schedule failed:", error);
      return `I couldn't schedule the interviews right now. ${error instanceof Error ? error.message : "Please try again later."}`;
    }
  }

  private async exportResults(): Promise<string> {
    const results = agentMemory.getSearchResults();
    if (!results || results.candidates.length === 0) {
      return "I don't have any search results to export. Let me search for candidates first.";
    }

    try {
      const blob = await recruitmentAPI.exportExcel(results.candidates);
      const url = URL.createObjectURL(blob);
      return `I've exported the recruitment results. [Download Excel](${url})`;
    } catch (error) {
      console.error("[AgenticOrchestrator] Export failed:", error);
      return `I couldn't export the results right now. ${error instanceof Error ? error.message : "Please try again later."}`;
    }
  }

  private async handleConversation(message: string): Promise<string> {
    // For normal conversation, we rely on the existing ChatService (Groq)
    // but we inject context about the current task and search results.
    // This is handled by the existing AIAssistant.handleConversation()
    // We return a marker that tells the caller to use the conversation engine.
    return "";
  }

  private buildAcknowledgeAndAsk(
    recruitment: RecruitmentContext,
    missing: MissingFieldResult
  ): string {
    const parts: string[] = [];

    // Acknowledge what we have
    const captured = this.formatRecruitmentBrief(recruitment);
    if (captured) {
      parts.push(captured);
    }

    // Ask for missing field
    if (missing.nextQuestion) {
      parts.push(missing.nextQuestion);
    }

    return parts.join("\n\n");
  }

  /** Role and skills are sufficient; other recruitment details are optional filters. */
  private isRecruitmentComplete(recruitment: RecruitmentContext): boolean {
    return Boolean(recruitment.role && recruitment.skills.length > 0);
  }

  private formatRecruitmentBrief(entities: RecruitmentContext): string {
    const lines: string[] = [];

    if (entities.role) lines.push(`Role: ${entities.role}`);
    if (entities.openings) lines.push(`Openings: ${entities.openings}`);
    if (entities.location) lines.push(`Location: ${entities.location}`);
    if (entities.experience) lines.push(`Experience: ${entities.experience}`);
    if (entities.cgpa) lines.push(`Minimum CGPA: ${entities.cgpa}`);
    if (entities.workMode) lines.push(`Work mode: ${entities.workMode}`);

    return lines.join("\n");
  }
}

export const agenticOrchestrator = new AgenticOrchestrator();
export { agentMemory } from "./AgentMemory";
