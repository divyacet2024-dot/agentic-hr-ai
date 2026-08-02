/**
 * ConversationEngine.ts
 * Orchestrates the full conversational loop for the HR assistant.
 *
 * Pipeline (single responsibility per module, reused as-is):
 *   1. IntentDetector    -> detectIntent(message)
 *   2. EntityExtractor   -> extractEntities(message)
 *   3. Refine intent for ambiguous natural-language phrases
 *   4. ConversationMemory -> memory.update(entities)
 *   5. MissingFieldDetector -> detectMissingFields(memory.getMemory(), excludeFields)
 *   6. ResponseGenerator  -> generateResponse(intent, memory, missing)
 *
 * Phase 2.6:
 * - Accepts `excludeFields` so the manager can skip questions already asked.
 * - Accepts `inRecruitFlow` so a plain answer ("5 years", "7.5") while the AI
 *   is collecting a hiring brief is treated as a RECRUIT continuation instead
 *   of being reported as UNKNOWN.
 * - Refines ambiguous intents so natural phrases resolve correctly.
 */

import { IntentType, detectIntent } from "./IntentDetector";
import { HiringEntities, extractEntities } from "./EntityExtractor";
import { ConversationMemory } from "./ConversationMemory";
import {
  MissingFieldResult,
  detectMissingFields,
} from "./MissingFieldDetector";
import {
  ConversationResponse,
  generateResponse,
} from "./ResponseGenerator";

/**
 * Options to control one processing turn.
 */
export interface EngineOptions {
  /** Field keys that should not be asked again (already asked). */
  excludeFields?: string[];
  /** True when the AI is in the middle of collecting a hiring brief. */
  inRecruitFlow?: boolean;
}

/**
 * Structured result returned by the engine for each user message.
 */
export interface ConversationTurn {
  /** The intent detected for the current message. */
  intent: IntentType;
  /** Entities extracted from the current message only. */
  entities: HiringEntities;
  /** Full accumulated hiring memory after this turn. */
  memory: HiringEntities;
  /** Fields still missing from the hiring brief. */
  missingFields: string[];
  /** The assistant reply for this turn. */
  reply: ConversationResponse;
}

/**
 * ConversationEngine
 * Wraps the intent/entity/memory/missing-field pipeline and exposes
 * a minimal API for the UI/manager: process(), getState(), and reset().
 */
export class ConversationEngine {
  private memory: ConversationMemory;
  private lastIntent: IntentType;
  private pendingField: string | null;

  constructor() {
    this.memory = new ConversationMemory();
    this.lastIntent = IntentType.UNKNOWN;
    this.pendingField = null;
  }

  /**
   * Processes a single user message through the full pipeline.
   *
   * @param message - Raw text input from the HR user.
   * @param options - Optional flags (excludeFields, inRecruitFlow).
   * @returns A ConversationTurn with the reply and updated state.
   */
  process(message: string, options: EngineOptions = {}): ConversationTurn {
    // 1. Detect intent
    let intent = detectIntent(message);

    // 2. Extract entities from this message
    const entities = extractEntities(message);

    // 3. Refine ambiguous intents (e.g. "Export the shortlist",
    //    "Schedule interviews for shortlisted candidates",
    //    "We need 20 AI Engineers").
    intent = this.refineIntent(intent, message, entities);

    // 4. Phase 2.6: if we are collecting a hiring brief and the user just
    //    typed an answer (no strong keyword), keep the recruit flow active.
    if (options.inRecruitFlow && intent === IntentType.UNKNOWN) {
      intent = IntentType.RECRUIT;
    }
    this.lastIntent = intent;

    // 5. Resolve a bare answer ("8.5", "5", "Hybrid", "Pune") against the
    //    question the AI is currently waiting on. This lets the HR reply to
    //    the prompt without repeating context keywords like "CGPA" or
    //    "openings". Only applies while collecting a hiring brief.
    const resolvedEntities = this.resolveBareAnswer(intent, message, entities);

    // 6. Update conversation memory (ignores nulls)
    this.memory.update(resolvedEntities);

    // 7. Determine which fields are still missing (skip already-asked)
    const currentMemory = this.memory.getMemory();
    const missing: MissingFieldResult = detectMissingFields(
      currentMemory,
      options.excludeFields ?? []
    );

    // 8. Track the next question asked so a bare answer in the next turn can
    //    be mapped to the correct field.
    if (missing.nextField) {
      this.pendingField = missing.nextField;
    } else {
      this.pendingField = null;
    }

    // 9. Generate the assistant reply
    const reply = generateResponse(intent, currentMemory, missing);

    return {
      intent,
      entities: resolvedEntities,
      memory: currentMemory,
      missingFields: missing.missingFields,
      reply,
    };
  }

  /**
   * Resolves a bare answer to the question currently being asked.
   *
   * When the AI asks "What is the minimum CGPA requirement?" and the HR
   * replies just "8.5", the raw entity extractor returns no CGPA (the CGPA
   * regex requires the word "cgpa"). This step maps a plain numeric/answer
   * to the pending field, keeping the extraction logic simple and single
   * responsibility (SOLID).
   *
   * @param intent - The detected (refined) intent for this turn.
   * @param message - The raw user message.
   * @param entities - Entities extracted by EntityExtractor.
   * @returns Entities merged with any bare-answer resolution.
   */
  private resolveBareAnswer(
    intent: IntentType,
    message: string,
    entities: HiringEntities
  ): HiringEntities {
    // Only resolve bare answers while actively collecting a hiring brief.
    if (intent !== IntentType.RECRUIT || !this.pendingField) {
      return entities;
    }

    const trimmed = message.trim();
    if (!trimmed) return entities;

    const resolved: HiringEntities = { ...entities };
    const alreadyCaptured = Object.values(entities).some((v) => v !== null);

    // A message that already has explicit entity values (e.g. "5 years in
    // Bangalore") should be left to the normal extractor.
    if (alreadyCaptured && !/^\d+(\.\d+)?$/.test(trimmed)) {
      return entities;
    }

    switch (this.pendingField) {
      case "openings": {
        const match = trimmed.match(/\d+/);
        if (match) resolved.openings = Number(match[0]);
        break;
      }
      case "cgpa": {
        const match = trimmed.match(/(\d+(?:\.\d+)?)/);
        if (match) resolved.cgpa = match[1];
        break;
      }
      case "experience": {
        const match = trimmed.match(/(\d+)/);
        if (match) resolved.experience = `${match[1]} years`;
        break;
      }
      case "location": {
        if (!entities.location) resolved.location = trimmed;
        break;
      }
      case "workMode": {
        const lower = trimmed.toLowerCase();
        if (/(remote|hybrid|onsite)/.test(lower)) {
          const match = lower.match(/(remote|hybrid|onsite)/);
          if (match) resolved.workMode = match[0];
        }
        break;
      }
      default:
        break;
    }

    return resolved;
  }

  /**
   * Refines an intent when the keyword matcher is ambiguous or misses
   * a natural-language phrase. Keeps the module SOLID: this is a small,
   * isolated disambiguation step with a single purpose.
   *
   * @param intent - The raw detected intent.
   * @param message - The normalized user message.
   * @param entities - Extracted entities (used to detect recruit requests).
   * @returns The refined intent.
   */
  private refineIntent(
    intent: IntentType,
    message: string,
    entities: HiringEntities
  ): IntentType {
    const text = message.toLowerCase();

    // "Export the shortlist" -> EXPORT_EXCEL (shortlist is the export target)
    if (intent === IntentType.SHORTLIST && /\bexport\b|\bdownload\b|\breport\b/.test(text)) {
      return IntentType.EXPORT_EXCEL;
    }

    // "Schedule interviews for shortlisted candidates" -> SCHEDULE_INTERVIEW
    if (intent === IntentType.SHORTLIST && /\bschedule\b|\binterview\b/.test(text)) {
      return IntentType.SCHEDULE_INTERVIEW;
    }

    // "Find the best Python Developer" -> SEARCH_CANDIDATE
    if (intent === IntentType.UNKNOWN && /\bfind\b|\bbest\b|\blook(?:ing)? for\b|\btop\b/.test(text)) {
      return IntentType.SEARCH_CANDIDATE;
    }

    // "We need 20 AI Engineers" / "Hire 5 Java Developers" with a known role
    if (intent === IntentType.UNKNOWN && entities.role) {
      return IntentType.RECRUIT;
    }

    return intent;
  }

  /**
   * Returns the current hiring memory and last detected intent.
   */
  getState(): { memory: HiringEntities; lastIntent: IntentType } {
    return {
      memory: this.memory.getMemory(),
      lastIntent: this.lastIntent,
    };
  }

  /**
   * Clears the conversation memory and resets intent tracking.
   */
  reset(): void {
    this.memory.reset();
    this.lastIntent = IntentType.UNKNOWN;
    this.pendingField = null;
  }
}

