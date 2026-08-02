/**
 * ConversationManager.ts
 * High-level manager for the Intelligent HR Conversation (Phase 2.6).
 *
 * Responsibilities (single responsibility per concern, SOLID):
 *  - Conversation state: stage, asked questions, candidate context.
 *  - Workflow progression: drives the stages of a hiring interaction.
 *  - Response generation: delegates reply copy to ResponseGenerator.
 *  - Context memory: delegates entity memory to ConversationMemory via
 *    the engine, and tracks the current candidate being discussed.
 *
 * It wraps the existing ConversationEngine + conversation modules and does
 * NOT rewrite the architecture or touch any backend API.
 */

import { ConversationEngine } from "./ConversationEngine";
import { IntentType } from "./IntentDetector";
import { HiringEntities } from "./EntityExtractor";

/**
 * Named stages of the HR conversation workflow.
 */
export enum ConversationStage {
  IDLE = "IDLE",
  COLLECTING = "COLLECTING",
  SEARCHING = "SEARCHING",
  EXPLAINING = "EXPLAINING",
  SCHEDULING = "SCHEDULING",
  OFFER = "OFFER",
  EXPORT = "EXPORT",
  VERIFY = "VERIFY",
}

/**
 * The full result returned to the UI for each turn.
 */
export interface ManagerTurn {
  text: string;
  stage: ConversationStage;
  intent: IntentType;
  memory: HiringEntities;
  isComplete: boolean;
  nextField: string | null;
  candidate: string | null;
}

/**
 * Extracts a candidate name from a message ("Explain why Rahul was selected").
 * Simple heuristic: looks for a capitalized proper noun after "about",
 * "why", "for", "is", "who is", or a standalone name.
 */
function extractCandidateName(message: string): string | null {
  const normalized = message.trim();

  // "explain why Rahul was selected" / "who is Rahul" / "tell me about Rahul"
  const patterns = [
    /\b(?:about|why|for|is|regarding)\s+([A-Z][a-z]+)\b/,
    /\b(?:who is|tell me about|why was|why is)\s+([A-Z][a-z]+)\b/,
    /\b(?:candidate|profile of)\s+([A-Z][a-z]+)\b/,
  ];

  for (const pattern of patterns) {
    const match = normalized.match(pattern);
    if (match) return match[1];
  }

  return null;
}

/**
 * ConversationManager
 * Coordinates the conversation state, workflow progression, response
 * generation, and context memory for the HR assistant.
 */
export class ConversationManager {
  private engine: ConversationEngine;
  private stage: ConversationStage;
  private askedFields: string[];
  private candidate: string | null;

  constructor() {
    this.engine = new ConversationEngine();
    this.stage = ConversationStage.IDLE;
    this.askedFields = [];
    this.candidate = null;
  }

  /**
   * Processes one user message and advances the workflow.
   * @param message - Raw text input from the HR user.
   */
  process(message: string): ManagerTurn {
    const inRecruitFlow = this.stage === ConversationStage.COLLECTING;

    // Track candidate context for explain/intent messages.
    const detectedCandidate = extractCandidateName(message);
    if (detectedCandidate) this.candidate = detectedCandidate;

    // Run the engine (passing already-asked fields to avoid repeats).
    const turn = this.engine.process(message, {
      excludeFields: this.askedFields,
      inRecruitFlow,
    });

    // Workflow progression based on the detected intent.
    switch (turn.intent) {
      case IntentType.GREETING:
        this.stage = ConversationStage.IDLE;
        break;

      case IntentType.RECRUIT:
        this.stage =
          turn.reply.isComplete
            ? ConversationStage.SEARCHING
            : ConversationStage.COLLECTING;
        break;

      case IntentType.SEARCH_CANDIDATE:
        this.stage = ConversationStage.SEARCHING;
        break;

      case IntentType.EXPLAIN_CANDIDATE:
        this.stage = ConversationStage.EXPLAINING;
        break;

      case IntentType.SCHEDULE_INTERVIEW:
        this.stage = ConversationStage.SCHEDULING;
        break;

      case IntentType.GENERATE_OFFER:
        this.stage = ConversationStage.OFFER;
        break;

      case IntentType.EXPORT_EXCEL:
        this.stage = ConversationStage.EXPORT;
        break;

      case IntentType.VERIFY_DOCUMENT:
        this.stage = ConversationStage.VERIFY;
        break;

      default:
        // UNKNOWN: keep current stage.
        break;
    }

    // Track which question was asked so it is never asked again.
    if (turn.reply.nextField && !this.askedFields.includes(turn.reply.nextField)) {
      this.askedFields.push(turn.reply.nextField);
    }

    return {
      text: turn.reply.text,
      stage: this.stage,
      intent: turn.intent,
      memory: turn.memory,
      isComplete: turn.reply.isComplete,
      nextField: turn.reply.nextField,
      candidate: this.candidate,
    };
  }

  /**
   * Returns the current conversation snapshot.
   */
  getState(): {
    stage: ConversationStage;
    memory: HiringEntities;
    askedFields: string[];
    candidate: string | null;
  } {
    return {
      stage: this.stage,
      memory: this.engine.getState().memory,
      askedFields: [...this.askedFields],
      candidate: this.candidate,
    };
  }

  /**
   * Resets the manager, engine memory, and workflow state.
   */
  reset(): void {
    this.engine.reset();
    this.stage = ConversationStage.IDLE;
    this.askedFields = [];
    this.candidate = null;
  }
}

