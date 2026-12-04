// One microphone stream for everything: detecting speech, recording it, and the waveform.
import { encodeWav, Vad } from "@/voice/vad";

const PREROLL_S = 0.45; // keep a little audio from before speech was detected, so first words aren't cut
const BLOCK = 1024;
const WORKLET = `registerProcessor("tap", class extends AudioWorkletProcessor {
  constructor() { super(); this.buf = new Float32Array(${BLOCK}); this.n = 0; }
  process(inputs) {
    const ch = inputs[0][0];
    if (ch) for (let i = 0; i < ch.length; i++) {
      this.buf[this.n++] = ch[i];
      if (this.n === ${BLOCK}) { this.port.postMessage(this.buf.slice()); this.n = 0; }
    }
    return true;
  }
});`;

export interface MicHandlers {
  agentAudible: () => boolean;
  onStart: () => void;
  onEnd: (wav: Blob) => void;
}

export interface Mic {
  falseAlarm: () => void;
  samples: () => Uint8Array;
  close: () => void;
}

/** Why voice can't start on this page, in words for the customer, or null. */
export function micProblem(): string | null {
  if (!window.isSecureContext) return "Voice needs a secure (https) page. It also works on localhost.";
  if (!navigator.mediaDevices?.getUserMedia || typeof AudioWorkletNode === "undefined") {
    return "This browser can't use a microphone here. Please try Chrome, Edge or Safari.";
  }
  return null;
}

export function micErrorText(err: unknown): string {
  const name = err instanceof DOMException ? err.name : "";
  if (name === "NotAllowedError") return "Microphone access is blocked. Allow it in the address bar, then turn voice on again.";
  if (name === "NotFoundError") return "No microphone was found on this device.";
  if (name === "NotReadableError") return "Another app is using the microphone. Close it, then turn voice on again.";
  return "The microphone could not be started. Please try again.";
}

export async function openMic(handlers: MicHandlers): Promise<Mic> {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
  });
  const context = new AudioContext();
  const close = () => {
    stream.getTracks().forEach((t) => t.stop());
    void context.close().catch(() => undefined);
  };
  try {
    await context.resume();
    const url = URL.createObjectURL(new Blob([WORKLET], { type: "text/javascript" }));
    await context.audioWorklet.addModule(url).finally(() => URL.revokeObjectURL(url));
    const source = context.createMediaStreamSource(stream);
    const analyser = context.createAnalyser();
    analyser.fftSize = 1024;
    const scope = new Uint8Array(analyser.fftSize);
    const tap = new AudioWorkletNode(context, "tap");
    const mute = context.createGain(); // keeps the graph running without playing the mic back
    mute.gain.value = 0;
    source.connect(analyser);
    source.connect(tap).connect(mute).connect(context.destination);

    const vad = new Vad();
    const blockMs = (BLOCK / context.sampleRate) * 1000;
    const prerollBlocks = Math.ceil((PREROLL_S * context.sampleRate) / BLOCK);
    let blocks: Float32Array[] = [];
    tap.port.onmessage = (e: MessageEvent<Float32Array>) => {
      const block = e.data;
      blocks.push(block);
      let sum = 0;
      for (const x of block) sum += x * x;
      const event = vad.push(Math.sqrt(sum / block.length), blockMs, handlers.agentAudible());
      if (event === "start") handlers.onStart();
      if (event === "end") {
        const all = new Float32Array(blocks.length * BLOCK);
        blocks.forEach((b, i) => all.set(b, i * BLOCK));
        blocks = [];
        handlers.onEnd(encodeWav(all, context.sampleRate));
      } else if (!vad.speaking && blocks.length > prerollBlocks) {
        blocks.splice(0, blocks.length - prerollBlocks);
      }
    };
    return {
      falseAlarm: () => vad.falseAlarm(),
      samples: () => {
        analyser.getByteTimeDomainData(scope);
        return scope;
      },
      close: () => {
        tap.port.onmessage = null;
        close();
      },
    };
  } catch (err) {
    close();
    throw err;
  }
}
