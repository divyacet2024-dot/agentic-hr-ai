/**
 * ChatService.ts
 * Authenticated backend API for natural AI conversation.
 */

import { authenticatedFetch } from "../services/authenticatedFetch";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
const REQUEST_TIMEOUT_MS = 30000;

export interface Message {
  role: 'user' | 'assistant';
  text: string;
}

export interface GeminiResponse {
  text: string;
  error?: string;
  isError?: boolean;
  isUnavailable?: boolean;
}

/**
 * ChatService - Handles authenticated communication with the backend assistant.
 */
export class ChatService {
  private conversationHistory: Message[] = [];
  private readonly maxHistoryLength = 10;
  private knowUserName: string | null = null;
  private userId: string | null = null;
  private sessionId = this.createSessionId();

  setUserName(name: string | null): void {
    this.knowUserName = name || null;
    console.log('[ChatService] User name set:', this.knowUserName);
  }

  getUserName(): string | null {
    return this.knowUserName;
  }

  setUserId(userId: string | null): void {
    if (this.userId === userId) return;
    this.userId = userId;
    this.conversationHistory = [];
    this.sessionId = this.createSessionId(userId);
  }

  async chat(
    userMessage: string,
    context?: string,
    conversationMode = false,
    hiringRequest?: { role?: string; skills?: string[]; experience?: string | number; location?: string; headcount?: number; active?: boolean },
  ): Promise<GeminiResponse> {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);

    try {
      const response = await authenticatedFetch(`${API_BASE_URL}/api/assistant/chat`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          message: userMessage,
          session_id: this.sessionId,
          context,
          conversation_mode: conversationMode,
          hiring_request: hiringRequest,
        }),
        signal: controller.signal,
      });

      let payload: { answer?: unknown; detail?: unknown } = {};
      try {
        payload = await response.json();
      } catch {
        // A non-JSON error response is reported by the HTTP status below.
      }

      if (!response.ok) {
        const detail = typeof payload.detail === 'string' ? payload.detail : '';
        if (response.status === 503 && /AI service unavailable/i.test(detail)) {
          return { text: '', error: 'AI service unavailable', isError: true, isUnavailable: true };
        }
        throw new Error(detail || `Assistant request failed (${response.status}).`);
      }

      const answer = typeof payload.answer === 'string' ? payload.answer.trim() : '';
      if (!answer) {
        throw new Error('The assistant returned an empty response.');
      }

      this.addMessage('user', userMessage);
      this.addMessage('assistant', answer);
      return { text: answer };
    } catch (error) {
      const isUnavailable = error instanceof Error && (error.name === 'AbortError' || error instanceof TypeError);
      const message = isUnavailable
        ? 'AI service unavailable'
        : error instanceof Error
        ? error.message
        : 'Assistant request failed.';
      console.error('[ChatService] Assistant request failed:', message);
      return { text: '', error: message, isError: true, isUnavailable };
    } finally {
      clearTimeout(timeoutId);
    }
  }

  private createSessionId(userId: string | null = null, forceNew = false): string {
    const storageKey = userId ? `assistant_session_id:${userId}` : null;
    if (storageKey && typeof window !== 'undefined') {
      const storedSessionId = window.localStorage.getItem(storageKey);
      if (storedSessionId && !forceNew) return storedSessionId;
    }

    const sessionId = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID()
      : `assistant-${Date.now()}-${Math.random().toString(36).slice(2)}`;
    if (storageKey && typeof window !== 'undefined') {
      window.localStorage.setItem(storageKey, sessionId);
    }
    return sessionId;
  }

  private addMessage(role: 'user' | 'assistant', text: string): void {
    this.conversationHistory.push({ role, text });
    if (this.conversationHistory.length > this.maxHistoryLength) {
      this.conversationHistory = this.conversationHistory.slice(-this.maxHistoryLength);
    }
  }

  clearHistory(): void {
    this.conversationHistory = [];
    this.sessionId = this.createSessionId(this.userId, true);
  }

  getHistory(): Message[] {
    return [...this.conversationHistory];
  }

  setHistory(history: Message[]): void {
    this.conversationHistory = history.slice(-this.maxHistoryLength);
  }
}

export const chatService = new ChatService();
