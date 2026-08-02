/**
 * Enum representing all supported HR-related intents.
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
 * Structure for mapping keywords to specific intents.
 */
interface IntentMapping {
  intent: IntentType;
  keywords: string[];
}

/**
 * Configuration of intent patterns.
 * To extend the module, simply add new keywords or intents to this array.
 */
const INTENT_REGISTRY: IntentMapping[] = [
  {
    intent: IntentType.GREETING,
    keywords: ["hi", "hello", "hey", "greetings", "good morning", "good afternoon", "good evening"],
  },
  {
    intent: IntentType.RECRUIT,
   keywords: [
"hire",
"hiring",
"recruit",
"recruitment",
"need a developer",
"need engineer",
"need candidate",
"job opening",
"vacancy",
"position",
"fill this role",
"openings",
"new hire",
"looking for developer",
"looking for engineer"
]
  },
  {
    intent: IntentType.SHORTLIST,
    keywords: ["shortlist", "filter", "top candidates", "pick candidates", "select applicants"],
  },
  {
    intent: IntentType.EXPLAIN_CANDIDATE,
    keywords: ["explain", "why this candidate", "tell me about", "profile overview", "candidate details", "who is"],
  },
  {
    intent: IntentType.SEARCH_CANDIDATE,
    keywords: ["search", "find", "lookup", "query", "look for", "browse candidates"],
  },
  {
    intent: IntentType.SCHEDULE_INTERVIEW,
    keywords: ["schedule", "interview", "meeting", "book", "calendar", "set up call"],
  },
  {
    intent: IntentType.GENERATE_OFFER,
    keywords: ["offer", "generate contract", "employment letter", "proposal", "hiring package"],
  },
  {
    intent: IntentType.EXPORT_EXCEL,
    keywords: ["excel", "spreadsheet", "csv", "export", "download data", "report"],
  },
  {
    intent: IntentType.VERIFY_DOCUMENT,
    keywords: ["verify", "background check", "validate", "document check", "id verification", "proof"],
  },
];

/**
 * Detects the most likely HR intent from a given string message.
 *
 * Logic:
 * 1. Normalizes the input to lowercase.
 * 2. Matches keywords against the input.
 * 3. Weights matches based on keyword length (longer matches are usually more specific).
 *
 * @param message - The raw string input from the user.
 * @returns The best matching IntentType or IntentType.UNKNOWN.
 */
export function detectIntent(message: string): IntentType {
  if (!message || message.trim().length === 0) {
    return IntentType.UNKNOWN;
  }

  const normalizedMessage = message.toLowerCase();
  let bestMatch: IntentType = IntentType.UNKNOWN;
  let highestWeight = 0;

  for (const entry of INTENT_REGISTRY) {
    for (const keyword of entry.keywords) {
      const lowerKeyword = keyword.toLowerCase();

      // Check if the message contains the keyword as a substring or whole word
      if (normalizedMessage.includes(lowerKeyword)) {
        /**
         * Best Match Logic:
         * We use the length of the keyword as the "weight".
         * For example, "schedule interview" is more specific than just "interview".
         */
        const weight = lowerKeyword.length;
        if (weight > highestWeight) {
          highestWeight = weight;
          bestMatch = entry.intent;
        }
      }
    }
  }

  return bestMatch;
}

/**
 * Example usage metadata (Optional Type Export)
 */
export type IntentDetectionResult = {
  input: string;
  intent: IntentType;
};