/**
 * ConversationMemory.ts
 * Stores HR conversation state across multiple messages.
 */

import { HiringEntities } from "./EntityExtractor";

export class ConversationMemory {
  private memory: HiringEntities;

  constructor() {
    this.memory = {
      role: null,
      openings: null,
      location: null,
      experience: null,
      cgpa: null,
      workMode: null,
      education: null,
      skills: [],
    };
  }

  update(entities: Partial<HiringEntities>) {
    this.memory = {
      ...this.memory,
      ...Object.fromEntries(
        Object.entries(entities).filter(([_, value]) => value !== null)
      ),
    };
  }

  getMemory(): HiringEntities {
    return this.memory;
  }

  reset() {
    this.memory = {
      role: null,
      openings: null,
      location: null,
      experience: null,
      cgpa: null,
      workMode: null,
      education: null,
      skills: [],
    };
  }

  isComplete(): boolean {
    return (
      this.memory.role !== null &&
      this.memory.openings !== null &&
      this.memory.location !== null &&
      this.memory.experience !== null &&
      this.memory.education !== null &&
      this.memory.skills !== null &&
      this.memory.workMode !== null
    );
  }
}