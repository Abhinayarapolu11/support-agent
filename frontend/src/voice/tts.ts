// Text-to-speech queue (speechSynthesis). Calls onEnded when everything queued has been spoken.
// Also reports live captions: which part of the sentence has been spoken so far.
// hold() goes quiet at once when the customer starts talking; resume() carries on from the same word
// if it turned out not to be an interruption.

export interface Caption {
  text: string;
  spoken: number; // characters of `text` already spoken
}

// Some voices (notably on iOS) never fire word boundaries; then the whole sentence lights at once.
const BOUNDARY_GRACE_MS = 450;
// A browser with no voices never reports start or end. Move on instead of waiting for ever.
const START_TIMEOUT_MS = 4000;

const PREFERRED = [/natural.*en-?us|aria|jenny/i, /google us english/i, /samantha|ava|allison/i, /zira/i];

function pickVoice(): SpeechSynthesisVoice | null {
  const english = window.speechSynthesis.getVoices().filter((v) => /^en[-_]US/i.test(v.lang));
  for (const wanted of PREFERRED) {
    const found = english.find((v) => wanted.test(v.name));
    if (found) return found;
  }
  return english[0] ?? null;
}

export class Speaker {
  private queue: string[] = [];
  private current: string | null = null;
  private utterance: SpeechSynthesisUtterance | null = null; // kept, or Chrome may drop it before onend
  private wordAt = 0;
  private held = false;
  private run = 0; // events from a cancelled utterance carry an older number and are ignored

  constructor(
    private readonly onEnded: () => void,
    private readonly onCaption: (caption: Caption | null) => void = () => undefined,
    private readonly onNoVoice: () => void = () => undefined,
  ) {}

  /** Sound is coming out right now (or is about to). */
  get audible(): boolean {
    return this.current !== null && !this.held;
  }

  /** Part-way through saying something, even if paused for the customer. */
  get busy(): boolean {
    return this.current !== null;
  }

  speak(text: string): void {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) {
      this.onNoVoice();
      this.onEnded();
      return;
    }
    if (!text.trim()) return;
    this.queue.push(text);
    this.next();
  }

  hold(): void {
    if (this.held) return;
    this.held = true;
    this.silence();
  }

  resume(): void {
    if (!this.held) return;
    this.held = false;
    if (this.current !== null) this.play(this.current.slice(this.wordAt));
    else this.next();
  }

  cancel(): void {
    this.queue = [];
    this.current = null;
    this.held = false;
    this.silence();
    this.onCaption(null);
  }

  private silence(): void {
    this.run += 1;
    if (typeof window !== "undefined" && "speechSynthesis" in window) window.speechSynthesis.cancel();
  }

  private next(): void {
    if (this.held || this.current !== null) return;
    const text = this.queue.shift();
    if (text !== undefined) this.play(text);
  }

  private play(text: string): void {
    const run = ++this.run;
    this.current = text;
    this.wordAt = 0;
    const utterance = new SpeechSynthesisUtterance(text);
    this.utterance = utterance;
    const voice = pickVoice();
    if (voice) utterance.voice = voice;
    utterance.lang = "en-US";
    let sawBoundary = false;
    let grace: ReturnType<typeof setTimeout> | undefined;

    const finish = () => {
      if (run !== this.run) return;
      clearTimeout(grace);
      clearTimeout(stuck);
      this.run += 1; // a late second end event must not count
      this.current = null;
      this.utterance = null;
      if (this.queue.length > 0) {
        this.next();
        return;
      }
      this.onCaption(null);
      this.onEnded();
    };
    const stuck = setTimeout(() => {
      if (run !== this.run) return;
      this.onNoVoice();
      window.speechSynthesis.cancel();
      finish();
    }, START_TIMEOUT_MS);

    utterance.onstart = () => {
      if (run !== this.run) return;
      clearTimeout(stuck);
      this.onCaption({ text, spoken: 0 });
      grace = setTimeout(() => {
        if (run === this.run && !sawBoundary) this.onCaption({ text, spoken: text.length });
      }, BOUNDARY_GRACE_MS);
    };
    utterance.onboundary = (e) => {
      if (run !== this.run || (e.name && e.name !== "word")) return;
      sawBoundary = true;
      this.wordAt = e.charIndex;
      const length = e.charLength || (text.slice(e.charIndex).match(/^\S+/)?.[0].length ?? 0);
      this.onCaption({ text, spoken: Math.min(text.length, e.charIndex + length) });
    };
    utterance.onend = finish;
    utterance.onerror = finish;
    window.speechSynthesis.speak(utterance);
  }
}

// Split a caption into words, each marked spoken or not (for the karaoke-style display).
export function captionWords(c: Caption): { word: string; spoken: boolean; current: boolean }[] {
  const out: { word: string; spoken: boolean; current: boolean }[] = [];
  const re = /\S+/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(c.text)) !== null) {
    const end = m.index + m[0].length;
    out.push({ word: m[0], spoken: end <= c.spoken, current: m.index < c.spoken && end >= c.spoken });
  }
  return out;
}
