/**
 * Targeted no-repeat test for the ConversationEngine.
 * Verifies that the engine never asks the same field twice while
 * collecting a hiring brief, and that answering in the assistant's
 * question order completes the brief cleanly.
 */
import { ConversationManager } from "./conversation/ConversationManager";
import { ConversationStage } from "./conversation/ConversationManager";
import { IntentType } from "./conversation/IntentDetector";

let passed = 0;
let failed = 0;

function assert(condition: boolean, label: string) {
  if (condition) {
    passed += 1;
    console.log(`  PASS  ${label}`);
  } else {
    failed += 1;
    console.error(`  FAIL  ${label}`);
  }
}

const manager = new ConversationManager();
const asked: string[] = [];
const seen: string[] = [];

// Start a recruit flow with only a role.
const first = manager.process("Hire a Java Developer");
assert(first.intent === IntentType.RECRUIT, "recruit intent detected");
assert(first.memory.role === "Java Developer", "role captured");
assert(!first.isComplete, "brief incomplete");
assert(first.nextField === "openings", `first question is openings (got ${first.nextField})`);
if (first.nextField) asked.push(first.nextField);

// Answer each question in the exact order the assistant asks.
const answerForField: Record<string, string> = {
  openings: "5",
  location: "Bangalore",
  experience: "3 years",
  cgpa: "8.5",
  workMode: "Hybrid",
};

let guard = 0;
while (!manager.getState().stage.includes("SEARCHING") && guard < 10) {
  const currentState = manager.getState();
  // Determine what the assistant is waiting on by running a probe.
  const pending = first.nextField; // not reliable after turn 1
  break;
}

// Walk the conversation using the manager's nextField from each reply.
let turn = first;
for (let i = 0; i < 6; i++) {
  if (turn.isComplete) break;
  const field = turn.nextField;
  if (!field) break;
  const answer = answerForField[field];
  if (!answer) {
    console.error(`      (no canned answer for "${field}")`);
    break;
  }
  turn = manager.process(answer);
  if (turn.nextField) {
    assert(!asked.includes(turn.nextField), `field "${turn.nextField}" not asked twice`);
    asked.push(turn.nextField);
  }
  seen.push(field);
}

assert(
  ["openings", "location", "experience", "cgpa", "workMode"].every((f) => seen.includes(f)),
  `all 5 fields answered (got ${seen.join(", ")})`
);
assert(turn.isComplete, "brief completed after answering in order");
assert(manager.getState().stage === ConversationStage.SEARCHING, "stage advanced to SEARCHING");

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);

