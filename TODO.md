# Agentic HR AI — Voice & Conversation Fixes

## Goals
1. Gemini is the primary conversation engine; ResponseGenerator only an emergency fallback on 429/network/timeout.
2. Use authenticated user profile (AuthContext) as AI identity — no name prompts, no hardcoded "Priya".
3. Robust intent detection via regex + semantic role matching.
4. Fix SpeechRecognition (continuous, interim, permissions, onend auto-restart).
5. Fix SpeechSynthesis (voiceschanged, voice selection, chunked speak, onend).
6. Continuous Alexa-like voice loop (AI speaks → listens → user → AI → listens).
7. Preserve all recruitment workflows; auto-invoke on recruit intent.
8. Detailed console logging for Gemini, Voice, Intent, Workflow, Speech.

## Steps
- [x] IntentDetector.ts — regex + semantic/keyword role-based matching
- [x] ChatService.ts — retry/backoff on 429, timeout, richer system prompt, logging
- [x] AIAssistant.ts — Gemini primary; emergency fallback only; user identity; no hardcoded greeting
- [x] VoiceManager.ts — fix SpeechRecognition + SpeechSynthesis; continuous loop support; logging
- [x] VoiceConversationController.ts — continuous loop; use authenticated user identity; no 'Priya'
- [x] UI: ConversationDashboard.tsx, AIExecutiveHome.tsx, VoiceAssistantWidget.tsx, VoiceManager singleton — remove 'Priya', use user.name
- [x] AppSidebar.tsx — replace hardcoded 'Priya Sharma' with authenticated user name
- [x] Type-check frontend (tsc --noEmit passes)
- [x] Removed ResponseGenerator dependency from AIAssistant fallback path (graceful UI error instead)
