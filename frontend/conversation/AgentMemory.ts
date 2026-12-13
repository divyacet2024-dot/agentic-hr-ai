/**
 * AgentMemory.ts
 * Structured conversation state for the agentic HR assistant.
 *
 * Tracks:
 *  - User identity
 *  - Current task / workflow stage
 *  - Recruitment context (role, openings, filters, etc.)
 *  - Search results and candidate context
 *  - Conversation history (last N messages)
 */

import { HiringEntities } from "./EntityExtractor";
import { IntentType } from "./IntentDetector";

export interface RecruitmentContext {
  role: string | null;
  openings: number | null;
  location: string | null;
  experience: string | null;
  cgpa: string | null;
  workMode: string | null;
  education: string | null;
  skills: string[];
  filters: string[];
  candidateLimit: number | null;
}

export interface SearchResult {
  query: string;
  timestamp: number;
  candidates: any[];
  totalFound: number;
  eligibleCandidates: number;
}

export interface CandidateContext {
  name: string | null;
  explanation: any | null;
  score: number | null;
}

export interface AgentWorkflow {
  currentStep: string | null;
  status: "idle" | "active" | "paused" | "completed" | "error";
  shortlist: any | null;
  lastAction: string | null;
}

export interface ConversationMessage {
  role: "user" | "assistant";
  text: string;
  timestamp: number;
  metadata?: {
    intent?: IntentType;
    isWorkflow?: boolean;
    toolUsed?: string;
  };
}

export interface AgentMemoryState {
  user: {
    id: string | null;
    name: string | null;
  };
  task: string | null;
  recruitment: RecruitmentContext;
  searchResults: SearchResult | null;
  candidateContext: CandidateContext;
  workflow: AgentWorkflow;
  conversation: {
    messages: ConversationMessage[];
    lastUserMessage: string | null;
    lastAssistantMessage: string | null;
  };
}

const INITIAL_RECRUITMENT: RecruitmentContext = {
  role: null,
  openings: null,
  location: null,
  experience: null,
  cgpa: null,
  workMode: null,
  education: null,
  skills: [],
  filters: [],
  candidateLimit: null,
};

const INITIAL_WORKFLOW: AgentWorkflow = {
  currentStep: null,
  status: "idle",
  shortlist: null,
  lastAction: null,
};

const INITIAL_SEARCH: SearchResult = {
  query: "",
  timestamp: 0,
  candidates: [],
  totalFound: 0,
  eligibleCandidates: 0,
};

const INITIAL_CANDIDATE: CandidateContext = {
  name: null,
  explanation: null,
  score: null,
};

export class AgentMemory {
  private state: AgentMemoryState;
  private maxMessages = 50;

  constructor() {
    this.state = {
      user: {
        id: null,
        name: null,
      },
      task: null,
      recruitment: { ...INITIAL_RECRUITMENT },
      searchResults: { ...INITIAL_SEARCH },
      candidateContext: { ...INITIAL_CANDIDATE },
      workflow: { ...INITIAL_WORKFLOW },
      conversation: {
        messages: [],
        lastUserMessage: null,
        lastAssistantMessage: null,
      },
    };
  }

  setUser(id: string | null, name: string | null): void {
    this.state.user.id = id;
    this.state.user.name = name;
  }

  getUserName(): string | null {
    return this.state.user.name;
  }

  setTask(task: string | null): void {
    this.state.task = task;
  }

  getTask(): string | null {
    return this.state.task;
  }

  updateRecruitment(entities: Partial<RecruitmentContext>): void {
    this.state.recruitment = {
      ...this.state.recruitment,
      ...Object.fromEntries(
        Object.entries(entities).filter(([_, v]) => v !== null && v !== undefined)
      ),
    };

    if (this.state.recruitment.role && !this.state.task) {
      this.state.task = "recruitment";
    }
  }

  getRecruitment(): RecruitmentContext {
    return { ...this.state.recruitment };
  }

  setSearchResults(result: Partial<SearchResult>): void {
    this.state.searchResults = {
      ...(this.state.searchResults || INITIAL_SEARCH),
      ...result,
      timestamp: Date.now(),
    };
  }

  getSearchResults(): SearchResult | null {
    if (!this.state.searchResults || !this.state.searchResults.timestamp) {
      return null;
    }
    return { ...this.state.searchResults };
  }

  setCandidateContext(ctx: Partial<CandidateContext>): void {
    this.state.candidateContext = {
      ...this.state.candidateContext,
      ...ctx,
    };
  }

  getCandidateContext(): CandidateContext {
    return { ...this.state.candidateContext };
  }

  setWorkflow(workflow: Partial<AgentWorkflow>): void {
    this.state.workflow = {
      ...this.state.workflow,
      ...workflow,
    };
  }

  getWorkflow(): AgentWorkflow {
    return { ...this.state.workflow };
  }

  addMessage(role: "user" | "assistant", text: string, metadata?: ConversationMessage["metadata"]): void {
    const msg: ConversationMessage = {
      role,
      text,
      timestamp: Date.now(),
      metadata,
    };

    this.state.conversation.messages.push(msg);

    if (this.state.conversation.messages.length > this.maxMessages) {
      this.state.conversation.messages = this.state.conversation.messages.slice(-this.maxMessages);
    }

    if (role === "user") {
      this.state.conversation.lastUserMessage = text;
    } else {
      this.state.conversation.lastAssistantMessage = text;
    }
  }

  getMessages(): ConversationMessage[] {
    return [...this.state.conversation.messages];
  }

  getLastUserMessage(): string | null {
    return this.state.conversation.lastUserMessage;
  }

  getLastAssistantMessage(): string | null {
    return this.state.conversation.lastAssistantMessage;
  }

  isRecruitmentActive(): boolean {
    return (
      this.state.task === "recruitment" &&
      this.state.workflow.status === "active" &&
      ["RECRUIT", "SEARCH_CANDIDATE"].includes(this.state.workflow.currentStep ?? "") &&
      (this.state.recruitment.role !== null || this.state.recruitment.openings !== null)
    );
  }

  hasSearchResults(): boolean {
    return this.state.searchResults !== null && this.state.searchResults.candidates.length > 0;
  }

  getTopCandidates(limit?: number): any[] {
    if (!this.state.searchResults) return [];
    const candidates = this.state.searchResults.candidates;
    if (!limit || limit >= candidates.length) return [...candidates];
    return candidates.slice(0, limit);
  }

  getFullState(): AgentMemoryState {
    return JSON.parse(JSON.stringify(this.state));
  }

  reset(): void {
    this.state = {
      user: {
        id: this.state.user.id,
        name: this.state.user.name,
      },
      task: null,
      recruitment: { ...INITIAL_RECRUITMENT },
      searchResults: { ...INITIAL_SEARCH },
      candidateContext: { ...INITIAL_CANDIDATE },
      workflow: { ...INITIAL_WORKFLOW },
      conversation: {
        messages: [],
        lastUserMessage: null,
        lastAssistantMessage: null,
      },
    };
  }

  getSummary(): string {
    const parts: string[] = [];

    if (this.state.task) {
      parts.push(`Task: ${this.state.task}`);
    }

    const r = this.state.recruitment;
    if (r.role || r.openings) {
      const details = [r.role, r.openings ? `${r.openings} openings` : null, r.location, r.experience, r.workMode].filter(Boolean).join(", ");
      parts.push(`Recruitment: ${details}`);
    }

    if (this.state.searchResults && this.state.searchResults.candidates.length > 0) {
      parts.push(`Search: ${this.state.searchResults.totalFound} candidates found (${this.state.searchResults.eligibleCandidates} eligible)`);
    }

    if (this.state.candidateContext.name) {
      parts.push(`Discussing candidate: ${this.state.candidateContext.name}`);
    }

    return parts.join("\n") || "No active context";
  }
}

export const agentMemory = new AgentMemory();
