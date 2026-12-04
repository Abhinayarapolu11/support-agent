// Tell the user's speech apart from the agent's own voice picked up by the microphone (speakers).
// The browser's speech recognition hears text-to-speech output too, so without this the agent
// interrupts itself and can send its own words back as the user's message.

function words(text: string): string[] {
  return text.toLowerCase().match(/[a-z0-9']+/g) ?? [];
}

/** True when most of what was heard is words the agent just said. */
export function isEcho(heard: string, spoken: string, threshold = 0.6): boolean {
  const h = words(heard);
  if (h.length === 0) return true;
  const said = new Set(words(spoken));
  if (said.size === 0) return false;
  const hits = h.filter((w) => said.has(w)).length;
  return hits / h.length >= threshold;
}

/** Barge-in needs at least two words that are not an echo of the agent's speech. */
export function isBargeIn(heard: string, spoken: string): boolean {
  return words(heard).length >= 2 && !isEcho(heard, spoken);
}

/**
 * Drop a transcript as echo when it arrived while the agent was speaking (or just after) and either
 * repeats a phrase of the agent word for word, or is 3+ words that mostly repeat it.
 * One-word replies like "yes" or "no" are never dropped, so voice confirmations still work.
 */
export function shouldDropFinal(heard: string, spoken: string, agentAudible: boolean): boolean {
  if (!agentAudible) return false;
  const h = words(heard);
  // Two or more words exactly as the agent just said them, in the same order.
  if (h.length >= 2 && ` ${words(spoken).join(" ")} `.includes(` ${h.join(" ")} `)) return true;
  return h.length >= 3 && isEcho(heard, spoken);
}

const STOP_WORDS = new Set(["stop", "wait", "pause", "quiet", "hold on", "hang on", "stop talking", "ok stop", "okay stop", "wait stop", "stop stop"]);

/** "Stop" said over the agent means be quiet. It is not an answer, so it never reaches the agent. */
export function isStopWord(heard: string): boolean {
  return STOP_WORDS.has(words(heard).join(" "));
}
