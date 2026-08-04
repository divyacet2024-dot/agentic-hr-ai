/**
 * SpeakTextFormatter.ts
 * Normalizes ResponseGenerator reply text into speech-friendly text for TTS.
 *
 * The ResponseGenerator produces chat-optimized copy:
 *   - emoji ("👋")
 *   - bullet points ("• Role: ...")
 *   - multi-line breaks ("\n\n")
 *
 * Speech synthesis reads those characters awkwardly ("bullet", "emoji").
 * This module converts the reply into natural spoken sentences with pauses.
 *
 * Single responsibility (SOLID): formatting text for speech ONLY.
 * No conversation logic, no state, no browser API access.
 */

/**
 * Converts chat reply text into clean speech-friendly text.
 *
 * @param text - The reply text produced by ResponseGenerator (or any assistant text).
 * @returns A speech-optimized string.
 */
export function formatForSpeech(text: string): string {
  if (!text) return '';

  let spoken = text;

  // Strip emoji (including variation selectors and skin tones).
  spoken = spoken.replace(
    /[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\u{FE0F}\u{200D}]/gu,
    ''
  );

  // Replace bullet markers with spoken-friendly dashes and pauses.
  spoken = spoken.replace(/[•·▪▸►]/g, '... ');

  // Normalize newlines: blank-line breaks become a long pause (', '),
  // single newlines become a short pause (', ').
  spoken = spoken
    .replace(/\n\s*\n/g, '. ')
    .replace(/\n/g, ', ');

  // Collapse multiple spaces.
  spoken = spoken.replace(/[ \t]+/g, ' ');

  // Collapse repeated punctuation from emoji-stripping leftovers.
  spoken = spoken.replace(/\.{2,}/g, '.');
  spoken = spoken.replace(/,\s*,/g, ',');

  // Ensure sentence-like spacing around final period.
  spoken = spoken.replace(/\s+\./g, '.').trim();

  return spoken;
}

/**
 * Splits a long speech text into utterance-sized chunks (browser TTS engines
 * truncate very long utterances). Breaks on sentence boundaries when possible.
 *
 * @param text - The speech-friendly text.
 * @param maxChunkLength - Max characters per chunk (default 200).
 * @returns Array of chunk strings to speak sequentially.
 */
export function chunkForSpeech(text: string, maxChunkLength = 200): string[] {
  const trimmed = text.trim();
  if (!trimmed) return [];
  if (trimmed.length <= maxChunkLength) {
    return [trimmed];
  }

  const chunks: string[] = [];
  let remainder = trimmed;

  while (remainder.length > maxChunkLength) {
    const slice = remainder.slice(0, maxChunkLength);
    // Prefer to break at the last sentence end within the slice.
    const lastSentenceEnd = Math.max(
      slice.lastIndexOf('. '),
      slice.lastIndexOf('? '),
      slice.lastIndexOf('! ')
    );
    const breakAt = lastSentenceEnd > maxChunkLength * 0.5 ? lastSentenceEnd + 1 : maxChunkLength;

    chunks.push(remainder.slice(0, breakAt).trim());
    remainder = remainder.slice(breakAt).trim();
  }

  if (remainder) {
    chunks.push(remainder);
  }

  return chunks;
}
