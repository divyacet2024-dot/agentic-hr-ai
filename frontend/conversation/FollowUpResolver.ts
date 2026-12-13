/**
 * FollowUpResolver.ts
 * Detects and resolves follow-up language in user messages that modify
 * an existing active recruitment context.
 *
 * Examples:
 *   "Actually make that three."         -> openings: 3
 *   "Change the role to Java."          -> role: "Java Developer"
 *   "Only show candidates with 2+ years experience." -> experience: "2 years"
 *   "Show me the best three."           -> candidateLimit: 3
 *   "In Bangalore."                     -> location: "Bangalore"
 *   "Remote only."                      -> workMode: "Remote"
 */

import { IntentType } from "./IntentDetector";
import { RecruitmentContext } from "./AgentMemory";
import { parseCount } from "./EntityExtractor";

export interface FollowUpResult {
  isFollowUp: boolean;
  updates: Partial<RecruitmentContext>;
  candidateLimit: number | null;
  searchCommand: boolean;
}

const ROLE_ALIASES: Record<string, string> = {
  "ai engineer": "AI Engineer",
  "ml engineer": "ML Engineer",
  "machine learning engineer": "ML Engineer",
  "data scientist": "Data Scientist",
  "data engineer": "Data Engineer",
  "java developer": "Java Developer",
  "java developers": "Java Developer",
  "python developer": "Python Developer",
  "python developers": "Python Developer",
  "frontend developer": "Frontend Developer",
  "front end developer": "Frontend Developer",
  "backend developer": "Backend Developer",
  "back end developer": "Backend Developer",
  "full stack developer": "Full Stack Developer",
  "fullstack developer": "Full Stack Developer",
  "react developer": "React Developer",
  "node developer": "Node Developer",
  "devops engineer": "DevOps Engineer",
  "security engineer": "Cyber Security Engineer",
  "software engineer": "Software Engineer",
  "product manager": "Product Manager",
  "product designer": "Product Designer",
  "ux designer": "UX Designer",
  "ui designer": "UI Designer",
  "qa engineer": "QA Engineer",
  "technical writer": "Technical Writer",
  "database administrator": "Database Administrator",
  "cloud engineer": "Cloud Engineer",
  "mobile developer": "Mobile Developer",
  "ios developer": "iOS Developer",
  "android developer": "Android Developer",
};

const ROLE_KEYS = Object.keys(ROLE_ALIASES).sort((a, b) => b.length - a.length);
const ROLE_PATTERN = new RegExp(
  `\\b(${ROLE_KEYS.map((k) => k.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})\\b`,
  "i"
);

const LOCATION_REGEX = /\b(Bangalore|Bengaluru|Hyderabad|Chennai|Mumbai|Pune|Delhi|Noida|Gurgaon|Gurugram|Kolkata|Remote)\b/i;
const EXPERIENCE_REGEX = /(\d+)\s*(year|years|yr|yrs|month|months)/i;
const WORKMODE_REGEX = /\b(remote|hybrid|onsite)\b/i;
const OPENINGS_REGEX =
  /\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty)\b/i;

const CHANGE_TRIGGERS = /\b(change|update|modify|switch|replace|make it|make that|instead|actually)\b/i;
const SEARCH_TRIGGERS = /\b(show|display|find|search|get|list|best|top|strongest|strong)\b/i;
const LIMIT_TRIGGERS = /\b(show me the best|show me the top|show the best|show the top|top \d+|best \d+|strongest \d+)\b/i;

export function resolveFollowUp(
  message: string,
  currentContext: RecruitmentContext,
  currentIntent: IntentType
): FollowUpResult {
  const text = message.trim();
  if (!text) {
    return { isFollowUp: false, updates: {}, candidateLimit: null, searchCommand: false };
  }

  const lower = text.toLowerCase();
  const updates: Partial<RecruitmentContext> = {};
  let candidateLimit: number | null = null;
  let searchCommand = false;

  const hasExistingContext =
    currentContext.role !== null ||
    currentContext.openings !== null ||
    currentContext.location !== null;

  if (!hasExistingContext) {
    return { isFollowUp: false, updates: {}, candidateLimit: null, searchCommand: false };
  }

  // Detect "show me the best N" -> candidate limit
  const limitMatch = lower.match(/\b(?:show\s+(?:me\s+)?(?:the\s+)?(?:best|top|strongest|strong)\s+(\d+))\b/i);
  if (limitMatch) {
    candidateLimit = Number(limitMatch[1]);
    searchCommand = true;
  }

  // Detect plain "best N" or "top N"
  if (!candidateLimit) {
    const simpleLimit = lower.match(/\b(?:best|top|strongest)\s+(\d+)\b/i);
    if (simpleLimit) {
      candidateLimit = Number(simpleLimit[1]);
      searchCommand = true;
    }
  }

  // Detect role change
  const roleMatch = text.match(ROLE_PATTERN);
  if (roleMatch) {
    const canonical = ROLE_ALIASES[roleMatch[0].toLowerCase()];
    if (canonical && canonical !== currentContext.role) {
      updates.role = canonical;
    }
  }

  // Detect openings change
  const openingsMatch = text.match(OPENINGS_REGEX);
  const bareCount = text.match(new RegExp(`^${OPENINGS_REGEX.source}$`, "i"));
  const isAnsweringMissingOpeningCount =
    Boolean(bareCount) && currentContext.role !== null && currentContext.openings === null;
  if (
    openingsMatch &&
    (CHANGE_TRIGGERS.test(lower) ||
      /\b(?:need|hire|looking for|openings?)\b/i.test(lower) ||
      isAnsweringMissingOpeningCount)
  ) {
    const num = parseCount(openingsMatch[1]);
    if (num !== null && num !== currentContext.openings) {
      updates.openings = num;
    }
  }

  // Detect location
  const locationMatch = text.match(LOCATION_REGEX);
  if (locationMatch) {
    updates.location = locationMatch[0];
  }

  // Detect experience
  const experienceMatch = text.match(EXPERIENCE_REGEX);
  if (experienceMatch) {
    updates.experience = `${experienceMatch[1]} years`;
  }

  // Detect work mode
  const workModeMatch = text.match(WORKMODE_REGEX);
  if (workModeMatch) {
    updates.workMode = workModeMatch[0].charAt(0).toUpperCase() + workModeMatch[0].slice(1);
  }

  // Determine if this is a follow-up based on existing context and modifications
  const isFollowUp =
    hasExistingContext &&
    (Object.keys(updates).length > 0 ||
      candidateLimit !== null ||
      searchCommand ||
      CHANGE_TRIGGERS.test(lower) ||
      (currentIntent === IntentType.SEARCH_CANDIDATE && hasExistingContext));

  return {
    isFollowUp,
    updates,
    candidateLimit,
    searchCommand: searchCommand || (currentIntent === IntentType.SEARCH_CANDIDATE && hasExistingContext),
  };
}
