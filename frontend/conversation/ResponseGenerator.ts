/**
 * ResponseGenerator.ts
 * Generates the assistant's reply text based on the detected intent,
 * the current hiring memory, and any missing fields still to collect.
 *
 * Phase 2.6:
 * - Greeting matches the requested copy:
 *   "Hello Priya 👋 / I am RecruitAI. / How can I help you today?"
 * - Recruit replies now receive the optional `nextField` so callers can
 *   track which question was asked (used to avoid repeating questions).
 */

import { IntentType } from "./IntentDetector";
import { HiringEntities } from "./EntityExtractor";
import { MissingFieldResult } from "./MissingFieldDetector";

/**
 * Result of generating a conversational reply.
 */
export interface ConversationResponse {
  /** Human-friendly message shown in the chat UI. */
  text: string;
  /** Structured snapshot of the hiring brief at the time of the reply. */
  hiringBrief: HiringEntities;
  /** True when the recruitment brief is fully captured. */
  isComplete: boolean;
  /** Key of the question asked in this reply (null if none). */
  nextField: string | null;
}

/**
 * Formats the captured hiring brief into a readable summary.
 * @param entities - The current hiring memory.
 */
function formatHiringBrief(entities: HiringEntities): string {
  const lines: string[] = [];

  if (entities.role) lines.push(`• Role: ${entities.role}`);
  if (entities.openings) lines.push(`• Openings: ${entities.openings}`);
  if (entities.location) lines.push(`• Location: ${entities.location}`);
  if (entities.experience) lines.push(`• Experience: ${entities.experience}`);
  if (entities.cgpa) lines.push(`• Minimum CGPA: ${entities.cgpa}`);
  if (entities.workMode) lines.push(`• Work mode: ${entities.workMode}`);

  return lines.join("\n");
}

/**
 * Builds the assistant reply for a complete recruitment brief.
 * @param entities - The fully captured hiring memory.
 */
function buildCompleteRecruitReply(entities: HiringEntities): string {
  const summary = formatHiringBrief(entities);

  return [
    "Your hiring brief is complete. Here is the summary:",
    "",
    summary,
    "",
    "I will now search and rank matching candidates. Say \"shortlist candidates\" when you are ready.",
  ].join("\n");
}

/**
 * Builds the assistant reply for a recruitment intent that still
 * has missing information (asks the next question).
 * @param entities - The partial hiring memory.
 * @param missing - Detected missing fields and the next question.
 */
function buildIncompleteRecruitReply(
  entities: HiringEntities,
  missing: MissingFieldResult
): string {
  const captured = formatHiringBrief(entities);

  const parts: string[] = [];
  if (captured) {
    parts.push(`So far I have:\n${captured}`);
    parts.push("");
  }
  parts.push(missing.nextQuestion ?? "What else would you like to add?");

  return parts.join("\n");
}

/**
 * Generates the assistant reply for a given intent and hiring state.
 *
 * @param intent - The detected IntentType.
 * @param entities - The current hiring memory.
 * @param missing - Missing-field detection result.
 */
export function generateResponse(
  intent: IntentType,
  entities: HiringEntities,
  missing: MissingFieldResult
): ConversationResponse {
  const isComplete = missing.missingFields.length === 0;

  let text: string;

  switch (intent) {
    case IntentType.GREETING:
      text = "Hello Priya 👋\n\nI am RecruitAI.\n\nHow can I help you today?";
      break;

    case IntentType.RECRUIT:
      text = isComplete
        ? buildCompleteRecruitReply(entities)
        : buildIncompleteRecruitReply(entities, missing);
      break;

    case IntentType.SHORTLIST:
      text = "I will shortlist the best-fit candidates from the parsed resumes and rank them by eligibility.";
      break;

    case IntentType.EXPLAIN_CANDIDATE:
      text = "I can explain why each candidate was selected — share a candidate name or ask for the profile overview.";
      break;

    case IntentType.SEARCH_CANDIDATE:
      text = "I will search the candidate database and surface the most relevant profiles for the current requirements.";
      break;

    case IntentType.SCHEDULE_INTERVIEW:
      text = "I can schedule interviews for the shortlisted candidates. Say \"schedule\" with a candidate or date and I will set it up.";
      break;

    case IntentType.GENERATE_OFFER:
      text = "I will generate an offer letter for the selected candidate. Confirm the candidate and I will draft it.";
      break;

    case IntentType.EXPORT_EXCEL:
      text = "I will export the recruitment report to Excel for you.";
      break;

    case IntentType.VERIFY_DOCUMENT:
      text = "I will run a document verification / background check on the candidate's submitted documents.";
      break;

    case IntentType.UNKNOWN:
    default:
      text = "I am not sure I understood. Try a hiring request like \"I need to hire a Python developer\" or ask me to search, shortlist, schedule interviews, or export reports.";
      break;
  }

  return {
    text,
    hiringBrief: { ...entities },
    isComplete,
    nextField: missing.nextField,
  };
}

