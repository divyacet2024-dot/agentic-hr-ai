/**
 * Phase 2.5 smoke test — validates the Conversation Engine pipeline
 * (IntentDetector -> EntityExtractor -> ConversationMemory -> MissingFieldDetector -> ResponseGenerator)
 * exactly as wired in ConversationEngine.ts / ConversationManager.ts.
 */

import { ConversationManager, ConversationStage } from "./conversation/ConversationManager";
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

function run() {
  const manager = new ConversationManager();

  console.log("\n[1] Greeting");
  const greeting = manager.process("hello");
  assert(greeting.intent === IntentType.GREETING, "greeting -> GREETING");
  assert(greeting.text.includes("Hello Priya"), "greeting text mentions Priya");
  assert(greeting.text.includes("RecruitAI"), "greeting text mentions RecruitAI");

  console.log("\n[2] Full hiring request in one message");
  const recruit = manager.process(
    "I need to hire 5 AI Engineers in Bangalore with 3 years experience, 7.5 CGPA, remote"
  );
  assert(recruit.intent === IntentType.RECRUIT, "hiring request -> RECRUIT");
  assert(recruit.memory.role === "AI Engineer", `role extracted: ${recruit.memory.role}`);
  assert(recruit.memory.openings === 5, `openings extracted: ${recruit.memory.openings}`);
  assert(recruit.memory.location === "Bangalore", `location extracted: ${recruit.memory.location}`);
  assert(recruit.memory.experience !== null, "experience extracted");
  assert(recruit.memory.cgpa === "7.5", `cgpa extracted: ${recruit.memory.cgpa}`);
  assert(recruit.memory.workMode === "remote", `workMode extracted: ${recruit.memory.workMode}`);
  assert(recruit.isComplete === true, "brief is complete");
  assert(recruit.text.includes("Your hiring brief is complete"), "completion message shown");
  assert(recruit.stage === ConversationStage.SEARCHING, "stage advances to SEARCHING");

  console.log("\n[3] Partial request then follow-up answers (bare answer resolution)");
  const manager2 = new ConversationManager();
  const partial = manager2.process("We need a Python Developer in Pune");
  assert(partial.intent === IntentType.RECRUIT, "partial -> RECRUIT");
  assert(partial.isComplete === false, "brief not complete yet");
  assert(partial.memory.role === "Python Developer", `role extracted: ${partial.memory.role}`);
  assert(partial.memory.location === "Pune", `location extracted: ${partial.memory.location}`);
  // Engine asks in insertion order: role✓, openings, location✓, experience, cgpa, workMode
  assert(partial.nextField === "openings", `next field is openings (got ${partial.nextField})`);

  const answerOpenings = manager2.process("5");
  assert(answerOpenings.memory.openings === 5, `openings captured from bare answer: ${answerOpenings.memory.openings}`);
  assert(answerOpenings.nextField === "experience", `next field is experience (got ${answerOpenings.nextField})`);

  const answerExperience = manager2.process("4 years");
  assert(answerExperience.memory.experience !== null, "experience captured from answer");
  assert(answerExperience.nextField === "cgpa", `next field is cgpa (got ${answerExperience.nextField})`);

  const answerCgpa = manager2.process("8.5");
  assert(answerCgpa.memory.cgpa === "8.5", `cgpa captured from bare answer: ${answerCgpa.memory.cgpa}`);
  assert(answerCgpa.nextField === "workMode", `next field is workMode (got ${answerCgpa.nextField})`);

  const answerWorkMode = manager2.process("Hybrid");
  assert(answerWorkMode.memory.workMode === "Hybrid", `workMode captured from answer: ${answerWorkMode.memory.workMode}`);

  const complete = manager2.process("2 years");
  assert(complete.isComplete === true, "brief complete after answers");
  assert(complete.stage === ConversationStage.SEARCHING, "stage advances to SEARCHING");

  console.log("\n[4] No-repeat questions (answer in the assistant's order)");
  const manager3 = new ConversationManager();
  const startTurn = manager3.process("Hire a Java Developer");
  assert(startTurn.memory.role === "Java Developer", "role captured");
  assert(startTurn.nextField === "openings", `first question is openings (got ${startTurn.nextField})`);

  const answerForField: Record<string, string> = {
    openings: "5",
    location: "Bangalore",
    experience: "3 years",
    cgpa: "8.5",
    workMode: "Hybrid",
  };

  const asked: string[] = [];
  let t = startTurn;
  let guard = 0;
  while (!t.isComplete && guard < 6) {
    const field = t.nextField;
    if (!field) break;
    const answer = answerForField[field];
    assert(answer !== undefined, `canned answer exists for ${field}`);
    assert(!asked.includes(field), `field ${field} not asked twice`);
    asked.push(field);
    t = manager3.process(answer);
    guard += 1;
  }
  assert(
    ["openings", "location", "experience", "cgpa", "workMode"].every((f) => asked.includes(f)),
    `all 5 fields asked exactly once (got ${asked.join(", ")})`
  );
  assert(t.isComplete, "brief completed after answering in order");

  console.log("\n[5] Other intents");
  assert(manager.process("shortlist the top candidates").intent === IntentType.SHORTLIST, "shortlist");
  assert(manager.process("explain why Rahul was selected").intent === IntentType.EXPLAIN_CANDIDATE, "explain");
  assert(manager.process("find a good candidate").intent === IntentType.SEARCH_CANDIDATE, "search");
  assert(manager.process("schedule interviews").intent === IntentType.SCHEDULE_INTERVIEW, "schedule");
  assert(manager.process("generate an offer letter").intent === IntentType.GENERATE_OFFER, "offer");
  assert(manager.process("export to excel").intent === IntentType.EXPORT_EXCEL, "export");
  assert(manager.process("verify the document").intent === IntentType.VERIFY_DOCUMENT, "verify");

  console.log("\n[6] Reset");
  manager.reset();
  const afterReset = manager.getState();
  assert(afterReset.stage === ConversationStage.IDLE, "stage reset to IDLE");
  assert(afterReset.memory.role === null, "memory reset");

  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
}

run();

