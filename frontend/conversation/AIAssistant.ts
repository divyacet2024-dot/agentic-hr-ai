/**
 * AIAssistant.ts
 * Main orchestrator for RecruitAI - routes between workflow commands and AI conversation.
 *
 * Architecture:
 * - AgenticOrchestrator handles the full agentic loop (context, intent, tool execution)
 * - For normal conversation when AgenticOrchestrator returns empty: send to Groq via ChatService
 * - Uses the authenticated user profile (first name) for personalization.
 * - Never assumes or hardcodes a name like "Priya".
 */

import { detectIntent, IntentType, isInformationalQuery } from './IntentDetector';
import { ConversationEngine, ConversationTurn } from './ConversationEngine';
import { chatService, Message } from './ChatService';
import { extractEntities, HiringEntities } from './EntityExtractor';
import { agenticOrchestrator, AgenticTurn } from './AgenticOrchestrator';
import { agentMemory } from './AgentMemory';

export interface AssistantTurn {
  text: string;
  isWorkflow: boolean;
  intent?: IntentType;
  entities?: HiringEntities;
  isComplete?: boolean;
  nextField?: string | null;
  usedFallback?: boolean;
  /** Set when Gemini fails and we surface a graceful error to the user. */
  error?: boolean;
  unavailable?: boolean;
}

export type TurnListener = (turn: AssistantTurn) => void;

/**
 * AIAssistant - Main orchestrator for RecruitAI
 */
export class AIAssistant {
  private conversationEngine: ConversationEngine;
  private listeners: Set<TurnListener> = new Set();
  private isProcessing = false;
  private userName: string | null = null;
  private userId: string | null = null;

  constructor() {
    this.conversationEngine = new ConversationEngine();
  }

  /**
   * Set the authenticated user's first name for personalization.
   */
  setUserName(name: string | null): void {
    this.userName = name || null;
    agenticOrchestrator.setUserName(this.userName);
    chatService.setUserName(this.userName);
    console.log('[AIAssistant] User name set:', this.userName);
  }

  getUserName(): string | null {
    return this.userName;
  }

  setUserId(userId: string | null): void {
    this.userId = userId;
    chatService.setUserId(userId);
  }

  /**
   * Process a user message and return an AI response
   */
  async process(message: string): Promise<AssistantTurn> {
    console.log('[AIAssistant] Processing message:', message);

    if (this.isProcessing) {
      console.warn('[AIAssistant] Already processing a message, please wait');
      return {
        text: "I'm thinking about your previous message. Please wait a moment.",
        isWorkflow: false,
        usedFallback: true,
      };
    }

    this.isProcessing = true;

    try {
      const hostedTurn = await this.handleConversation(message);
      if (!hostedTurn.error) return hostedTurn;
      if (!hostedTurn.unavailable) return hostedTurn;

      // Keep typed workflows usable during an outage; normal operation always
      // uses the shared backend service and its tools/provider selection.
      const agenticTurn = await agenticOrchestrator.process(message);
      if (agenticTurn.isWorkflow || (agenticTurn.intent !== IntentType.UNKNOWN && agenticTurn.intent !== IntentType.GREETING)) {
        const result: AssistantTurn = {
          text: `${agenticTurn.text}\n\nAI service unavailable`,
          isWorkflow: agenticTurn.isWorkflow,
          intent: agenticTurn.intent,
          isComplete: agenticTurn.isComplete,
          nextField: agenticTurn.nextField,
          usedFallback: true,
          error: true,
          unavailable: true,
        };
        this.notifyListeners(result);
        return result;
      }
      return hostedTurn;
    } finally {
      this.isProcessing = false;
    }
  }

  /**
   * Handle workflow commands using the existing ConversationEngine.
   */
  private handleWorkflow(message: string, intent: IntentType): AssistantTurn {
    console.log('[AIAssistant] Executing workflow via ConversationEngine:', intent);
    const turn: ConversationTurn = this.conversationEngine.process(message, { excludeFields: [] });

    const result: AssistantTurn = {
      text: turn.reply.text,
      isWorkflow: true,
      intent: turn.intent,
      entities: turn.memory,
      isComplete: turn.reply.isComplete,
      nextField: turn.reply.nextField,
      usedFallback: false,
    };

    this.notifyListeners(result);
    return result;
  }

  /**
   * Handle normal conversation through the authenticated backend assistant.
   * If the hosted assistant fails (network, timeout, provider error), surface a graceful, non-canned
   * error to the UI. There is NO ResponseGenerator fallback.
   */
  private async handleConversation(message: string): Promise<AssistantTurn> {
    console.log('[AIAssistant] Sending to hosted assistant for conversation');

    try {
      const state = agentMemory.getFullState();
      const context = JSON.stringify({
        summary: agentMemory.getSummary(),
        recruitment: state.recruitment,
        searchResults: state.searchResults?.timestamp
          ? {
              query: state.searchResults.query,
              totalFound: state.searchResults.totalFound,
              eligibleCandidates: state.searchResults.eligibleCandidates,
              candidates: state.searchResults.candidates.slice(0, 5).map((candidate) => ({
                name: candidate.candidate_name || candidate.name || null,
                score: candidate.score ?? candidate.final_match_score ?? null,
                explanation: typeof candidate.explanation === 'string'
                  ? candidate.explanation.slice(0, 500)
                  : candidate.explanation?.executive_summary?.slice(0, 500) ?? null,
              })),
            }
          : null,
        candidate: state.candidateContext,
        recentConversation: state.conversation.messages.slice(-10).map(({ role, text }) => ({ role, text })),
      }).slice(0, 12000);
      const recruitment = state.recruitment;
      const extracted = extractEntities(message);
      const intent = detectIntent(message);
      const geminiResponse = await chatService.chat(message, context, true, {
        role: extracted.role ?? recruitment.role ?? undefined,
        skills: extracted.skills.length ? extracted.skills : recruitment.skills,
        experience: extracted.experience ?? recruitment.experience ?? undefined,
        location: extracted.location ?? recruitment.location ?? undefined,
        headcount: extracted.openings ?? recruitment.openings ?? undefined,
        ...(intent === IntentType.RECRUIT ? { active: true } : {}),
      });

      if (geminiResponse.error || !geminiResponse.text) {
        console.warn('[AIAssistant] Hosted assistant failed:', geminiResponse.error);
        return this.buildGracefulError(message, geminiResponse.error, geminiResponse.isUnavailable);
      }

      console.log('[AIAssistant] Assistant response received:', geminiResponse.text.substring(0, 100) + '...');

      const result: AssistantTurn = {
        text: geminiResponse.text,
        isWorkflow: false,
        usedFallback: false,
      };

      this.notifyListeners(result);
      return result;
    } catch (error) {
      console.error('[AIAssistant] Error in conversation:', error);
      const errorMessage = error instanceof Error ? error.message : 'Assistant request failed.';
      return this.buildGracefulError(message, errorMessage, false);
    }
  }

  /**
   * Build a graceful, non-canned error message when the AI service is
   * unavailable (e.g. 429 RESOURCE_EXHAUSTED, network error, timeout).
   * This is surfaced to the UI so the user knows the service is busy and
   * can retry — it never hands back a predefined ResponseGenerator reply.
   */
  buildGracefulError(message: string, errorMessage?: string, unavailable = true): AssistantTurn {
    const text = unavailable ? 'AI service unavailable' : errorMessage || 'Assistant request failed.';
    const result: AssistantTurn = {
      text,
      isWorkflow: false,
      usedFallback: false,
      error: true,
      unavailable,
    };
    return result;
  }

  /**
   * Subscribe to turn events
   */
  onTurn(listener: TurnListener): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  private notifyListeners(turn: AssistantTurn): void {
    this.listeners.forEach((listener) => listener(turn));
  }

  /**
   * Clear conversation history
   */
  clearHistory(): void {
    chatService.clearHistory();
    console.log('[AIAssistant] Conversation history cleared');
  }

  /**
   * Get conversation history
   */
  getHistory(): Message[] {
    return chatService.getHistory();
  }

  /**
   * Set a personalized greeting using the authenticated user's name.
   * Falls back to a neutral greeting if no name is provided (never "Priya").
   */
  setGreeting(userName: string): string {
    const name = userName?.trim() || null;
    let greeting: string;
    if (name) {
      greeting = `Hello ${name}! I'm RecruitAI, your intelligent recruitment assistant. I can help you hire candidates, search resumes, schedule interviews, and much more. How can I assist you today?`;
    } else {
      greeting = `Hello! I'm RecruitAI, your intelligent recruitment assistant. I can help you hire candidates, search resumes, schedule interviews, and much more. How can I assist you today?`;
    }

    // Add to chat history
    chatService['addMessage']('assistant', greeting);

    return greeting;
  }
}

// Singleton instance
export const aiAssistant = new AIAssistant();
