/**
 * MissingFieldDetector.ts
 * Determines which hiring details are still missing
 * and generates the next question for the HR.
 *
 * Phase 2.6:
 * - Adds `nextField` to the result so callers know which key was asked.
 * - Adds `getQuestionForField()` for direct question lookup.
 * - Adds an optional `excludeFields` parameter so a question that was
 *   already asked can be skipped -> the AI never repeats a question.
 * The default `detectMissingFields(data)` call remains fully backward compatible.
 */

import { HiringEntities } from "./EntityExtractor";

export interface MissingFieldResult {
  missingFields: string[];
  nextQuestion: string | null;
  /** The key of the field the nextQuestion refers to (Phase 2.6). */
  nextField: string | null;
}

const FIELD_QUESTIONS: Record<string, string> = {
  role: "What role are you hiring for?",
  openings: "How many openings are available?",
  location: "Which location is this hiring for?",
  experience: "What minimum experience is required?",
  cgpa: "What is the minimum CGPA requirement?",
  education: "What is the minimum education requirement?",
  workMode: "Should this role be Remote, Hybrid, or Onsite?",
  skills: "Which core technical skills should candidates have?",
};

/**
 * Returns the question text for a given field key.
 * @param field - The hiring field key.
 */
export function getQuestionForField(field: string): string {
  return FIELD_QUESTIONS[field] ?? "Could you provide more details?";
}

/**
 * Detects missing hiring fields and returns the next question to ask.
 *
 * @param data - The current hiring memory.
 * @param excludeFields - Optional set of field keys to skip (already asked).
 */
export function detectMissingFields(
  data: HiringEntities,
  excludeFields: string[] = []
): MissingFieldResult {
  const missingFields: string[] = [];
  const exclude = new Set(excludeFields);

  Object.entries(data).forEach(([key, value]) => {
    if (exclude.has(key)) return;
    if (value === null || value === "") {
      missingFields.push(key);
    }
  });

  const nextField = missingFields.length > 0 ? missingFields[0] : null;

  return {
    missingFields,
    nextQuestion: nextField ? FIELD_QUESTIONS[nextField] : null,
    nextField,
  };
}

