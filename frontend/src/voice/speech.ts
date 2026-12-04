// Browser speech-to-text (Web Speech API): words on screen while the customer is still talking, and a
// backup if the server can't transcribe. It fails in many browsers, so voice mode never depends on it.

interface RecognitionResult {
  isFinal: boolean;
  0: { transcript: string };
}
interface ResultEvent {
  resultIndex: number;
  results: ArrayLike<RecognitionResult>;
}
interface RecognitionLike {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((e: ResultEvent) => void) | null;
  onend: (() => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onspeechstart: (() => void) | null;
  start(): void;
  stop(): void;
}
type RecognitionCtor = new () => RecognitionLike;

export interface RecognizerHandlers {
  onInterim: (text: string) => void;
  onFinal: (text: string) => void;
  onSpeechStart: () => void;
}

export function speechRecognitionSupported(): boolean {
  if (typeof window === "undefined") return false;
  if (/android|iphone|ipad|mobile/i.test(navigator.userAgent)) return false; // phones allow one mic user at a time
  const w = window as unknown as Record<string, unknown>;
  return Boolean(w.SpeechRecognition || w.webkitSpeechRecognition);
}

export function createRecognizer(handlers: RecognizerHandlers) {
  const w = window as unknown as Record<string, RecognitionCtor | undefined>;
  const Ctor = w.SpeechRecognition ?? w.webkitSpeechRecognition;
  if (!Ctor) return null;

  const rec = new Ctor();
  rec.continuous = true;
  rec.interimResults = true;
  rec.lang = "en-US";
  let active = false;

  rec.onresult = (event) => {
    let interim = "";
    for (let i = event.resultIndex; i < event.results.length; i++) {
      const result = event.results[i];
      if (result.isFinal) handlers.onFinal(result[0].transcript.trim());
      else interim += result[0].transcript;
    }
    handlers.onInterim(interim);
  };
  rec.onspeechstart = () => handlers.onSpeechStart();
  rec.onerror = (e) => {
    if (e.error !== "no-speech" && e.error !== "aborted") active = false; // blocked or unsupported here
  };
  // Browsers stop recognition after silence; restart while the user still wants it on.
  rec.onend = () => {
    if (active) {
      try {
        rec.start();
      } catch {
        // already restarting
      }
    }
  };

  return {
    start() {
      active = true;
      try {
        rec.start();
      } catch {
        // already running
      }
    },
    stop() {
      active = false;
      rec.stop();
    },
  };
}
