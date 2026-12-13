/**
 * IntentDetector.ts
 * Detects HR intents from natural-language messages using a combination of
 * regex patterns and semantic keyword matching.
 *
 * Improvements over the previous naive substring matcher:
 *  - Regex-based phrase matching (word boundaries, plural tolerant).
 *  - Semantic role detection: a known role (Python Developer, Backend Engineer,
 *    React Developer, etc.) combined with a recruit trigger maps to RECRUIT.
 *  - Distinguishes RECRUIT (need to hire) from SEARCH_CANDIDATE (find existing
 *    candidates) based on phrasing.
 */

export enum IntentType {
  GREETING = "GREETING",
  RECRUIT = "RECRUIT",
  SHORTLIST = "SHORTLIST",
  EXPLAIN_CANDIDATE = "EXPLAIN_CANDIDATE",
  SEARCH_CANDIDATE = "SEARCH_CANDIDATE",
  SCHEDULE_INTERVIEW = "SCHEDULE_INTERVIEW",
  GENERATE_OFFER = "GENERATE_OFFER",
  EXPORT_EXCEL = "EXPORT_EXCEL",
  VERIFY_DOCUMENT = "VERIFY_DOCUMENT",
  UNKNOWN = "UNKNOWN",
}

/**
 * Canonical HR role names (singular). Used for semantic role-based intent
 * detection. Kept in sync with EntityExtractor.ROLE_ALIASES.
 */
const KNOWN_ROLES: string[] = [
  "ai engineer",
  "ml engineer",
  "machine learning engineer",
  "data scientist",
  "data engineer",
  "java developer",
  "python developer",
  "frontend developer",
  "front end developer",
  "backend developer",
  "back end developer",
  "full stack developer",
  "fullstack developer",
  "react developer",
  "node developer",
  "nodejs developer",
  "devops engineer",
  "cyber security engineer",
  "security engineer",
  "software engineer",
  "product manager",
  "product designer",
  "ux designer",
  "ui designer",
  "qa engineer",
  "quality assurance engineer",
  "technical writer",
  "database administrator",
  "cloud engineer",
  "site reliability engineer",
  "mobile developer",
  "ios developer",
  "android developer",
  "engineer",
  "developer",
  "scientist",
  "candidate",
];

/**
 * Triggers that indicate a recruitment/hiring request (need to hire new people).
 */
const RECRUIT_TRIGGERS = [
  /\b(?:need|need a|need to hire|need to recruit)\b/i,
  /\b(?:hire|hiring|recruit|recruiting|recruitment)\b/i,
  /\b(?:looking for|looking to hire|want to hire|want)\b/i,
  /\b(?:requir|require|requiring)\b/i,
  /\b(?:we need|we're hiring|we are hiring)\b/i,
  /\b(?:open position|job opening|vacancy|position to fill)\b/i,
  /\bfetch\b/i,
  /\bonboard\b/i,
  /\bsource\b/i,
];

/**
 * Triggers that indicate searching existing candidates (not hiring new).
 */
const SEARCH_TRIGGERS = [
  /\b(?:search|find|look for|lookup|query|browse|show me|list)\b/i,
  /\bcandidates?\b/i,
  /\bprofiles?\b/i,
  /\bapplicants?\b/i,
];

/**
 * Regex phrase patterns mapping directly to intents.
 * More specific phrases are matched first.
 */
const PHRASE_PATTERNS: { pattern: RegExp; intent: IntentType }[] = [
  {
    intent: IntentType.RECRUIT,
    pattern: /\b(?:need|hire|hiring|recruit|recruiting|want|looking for|require|fetch|onboard|source)\b.*\b(?:developer|engineer|scientist|designer|manager|analyst|candidate)s?\b/i,
  },
  {
    intent: IntentType.RECRUIT,
    pattern: /\b(?:a|an|some|three|3|two|2|five|5|twenty|20)\b.*\b(?:developer|engineer|scientist)s?\b/i,
  },
  {
    intent: IntentType.SEARCH_CANDIDATE,
    pattern: /\b(?:search|find|look for|lookup|query|browse|show me|list)\b.*\b(?:candidate|profile|applicant|resume)s?\b/i,
  },
  {
    intent: IntentType.SHORTLIST,
    pattern: /\b(?:shortlist|filter|top candidates|pick candidates|select applicants)\b/i,
  },
  {
    intent: IntentType.EXPLAIN_CANDIDATE,
    pattern: /\b(?:explain|why this candidate|tell me about|profile overview|candidate details|who is)\b/i,
  },
  {
    intent: IntentType.SCHEDULE_INTERVIEW,
    pattern: /\b(?:schedule|interview|meeting|book|calendar|set up call)\b/i,
  },
  {
    intent: IntentType.GENERATE_OFFER,
    pattern: /\b(?:offer|generate contract|employment letter|proposal|hiring package)\b/i,
  },
  {
    intent: IntentType.EXPORT_EXCEL,
    pattern: /\b(?:excel|spreadsheet|csv|export|download data|report)\b/i,
  },
  {
    intent: IntentType.VERIFY_DOCUMENT,
    pattern: /\b(?:verify|background check|validate|document check|id verification|proof)\b/i,
  },
  {
    intent: IntentType.GREETING,
    pattern: /\b(?:hi|hello|hey|greetings|good morning|good afternoon|good evening)\b/i,
  },
];

/**
 * Detects a known HR role within a message.
 * @param message - The raw input string.
 * @returns The matched role (lowercase) or null.
 */
export function detectRole(message: string): string | null {
  const text = message.toLowerCase().trim();
  if (!text) return null;

  // Match longer/more specific roles first.
  const sorted = [...KNOWN_ROLES].sort((a, b) => b.length - a.length);
  for (const role of sorted) {
    const escaped = role.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const plural = escaped.replace(/s$/, 's?');
    const re = new RegExp(`\\b${plural}\\b`, "i");
    if (re.test(text)) {
      return role;
    }
  }
  return null;
}

/**
 * Detects the most likely HR intent from a given string message.
 *
 * Strategy (priority order):
 *  1. Regex phrase patterns (specific intents).
 *  2. Semantic role detection: if a known role is present AND a recruit
 *     trigger is present -> RECRUIT.
 *  3. If a known role is present AND a search trigger is present (no recruit
 *     trigger) -> SEARCH_CANDIDATE.
 *  4. Keyword fallback for the remaining intent registry.
 *
 * @param message - The raw string input from the user.
 * @returns The best matching IntentType or IntentType.UNKNOWN.
 */
export function isInformationalQuery(message: string): boolean {
  const text = message.trim();
  if (!text) return false;

  const explicitAction = /^(?:(?:please|could you please|can you please|would you please)\s+)?(?:find|get|show|list|fetch|search|hire|recruit|schedule|book|shortlist|export|verify|generate|send|create)\b/i;
  const requestedAction = /^(?:can|could|would)\s+(?:you|we|i)\s+(?:please\s+)?(?:find|get|show|list|fetch|search|hire|recruit|schedule|book|shortlist|export|verify|generate|send|create)\b/i;
  if (explicitAction.test(text) || requestedAction.test(text)) return false;
  const informationalWithActionWord = /^(?:what|why|how|when|where|who|which|should|is|are|do|does|can|could|would|will)\b.*\b(?:find|search|hire|recruit|schedule|book|shortlist|export|verify|generate|send|create)\b/i;
  if (informationalWithActionWord.test(text)) return true;

  return /^(?:and\s+)?(?:what|why|how|when|where|who|which|should|is|are|do|does|can|could|would|will|tell)\b/i.test(text) ||
    /^(?:explain|tell me about|help me understand|i want to know|i'd like to know|i'm curious about|(?:can|could|would) you (?:explain|clarify|tell me))\b/i.test(text);
}

export function detectIntent(message: string): IntentType {
  if (!message || message.trim().length === 0) {
    return IntentType.UNKNOWN;
  }

  const text = message.toLowerCase().trim();

  console.log('[IntentDetector] Detecting intent for:', `"${message}"`);

  // 1. Regex phrase patterns.
  for (const { pattern, intent } of PHRASE_PATTERNS) {
    if (pattern.test(text)) {
      console.log('[IntentDetector] Phrase matched ->', intent);
      // For greeting, require it to be greeting-only (not a mixed work request).
      if (intent === IntentType.GREETING && /\b(?:hire|need|find|search|schedule)\b/.test(text)) {
        // "hello, I need..." is actually a work request, fall through.
      } else {
        return intent;
      }
    }
  }

  // 2 & 3. Semantic role-based detection.
  const role = detectRole(text);
  const hasRecruitTrigger = RECRUIT_TRIGGERS.some((re) => re.test(text));
  const hasSearchTrigger = SEARCH_TRIGGERS.some((re) => re.test(text));

  if (role && hasRecruitTrigger) {
    console.log('[IntentDetector] Role + recruit trigger -> RECRUIT (role:', role + ')');
    return IntentType.RECRUIT;
  }

  if (role && hasSearchTrigger && !hasRecruitTrigger) {
    console.log('[IntentDetector] Role + search trigger -> SEARCH_CANDIDATE (role:', role + ')');
    return IntentType.SEARCH_CANDIDATE;
  }

  // 4. Bare keyword fallback registry.
  const REGISTRY: { intent: IntentType; keywords: string[] }[] = [
    {
      intent: IntentType.RECRUIT,
      keywords: ["hire", "hiring", "recruit", "recruitment", "job opening", "vacancy", "position", "openings", "new hire", "need"],
    },
    {
      intent: IntentType.SHORTLIST,
      keywords: ["shortlist", "filter"],
    },
    {
      intent: IntentType.EXPLAIN_CANDIDATE,
      keywords: ["explain", "profile", "who is", "tell me about"],
    },
    {
      intent: IntentType.SEARCH_CANDIDATE,
      keywords: ["search", "find", "lookup", "look for", "browse"],
    },
    {
      intent: IntentType.SCHEDULE_INTERVIEW,
      keywords: ["schedule", "interview", "meeting", "book", "calendar"],
    },
    {
      intent: IntentType.GENERATE_OFFER,
      keywords: ["offer", "contract", "proposal"],
    },
    {
      intent: IntentType.EXPORT_EXCEL,
      keywords: ["excel", "spreadsheet", "csv", "export", "report"],
    },
    {
      intent: IntentType.VERIFY_DOCUMENT,
      keywords: ["verify", "background check", "validate"],
    },
    {
      intent: IntentType.GREETING,
      keywords: ["hi", "hello", "hey", "greetings"],
    },
  ];

  let bestMatch: IntentType = IntentType.UNKNOWN;
  let highestWeight = 0;

  for (const entry of REGISTRY) {
    for (const keyword of entry.keywords) {
      if (text.includes(keyword)) {
        const weight = keyword.length;
        if (weight > highestWeight) {
          highestWeight = weight;
          bestMatch = entry.intent;
        }
      }
    }
  }

  console.log('[IntentDetector] Resolved intent:', bestMatch);
  return bestMatch;
}

/**
 * Example usage metadata (Optional Type Export)
 */
export type IntentDetectionResult = {
  input: string;
  intent: IntentType;
};
