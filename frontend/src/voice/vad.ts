// Voice activity detection: finds where the customer starts and stops talking. Pure, no browser APIs.
//
// The microphone also hears the agent through the speakers. While the agent talks, the level it
// leaks into the mic is measured, and only something clearly louder counts as an interruption.

export const START_MS = 160; // this much speech in a row starts an utterance
export const INTERRUPT_MS = 240; // a bit more while the agent is talking
export const END_MS = 900; // this much silence ends it
export const MAX_MS = 25_000;
const ECHO_LEARN_MS = 450;
const FLOOR = 0.012;

export type VadEvent = "start" | "end" | null;

export class Vad {
  private noise = 0.004;
  private echo = 0;
  private echoMs = 0;
  private echoFactor = 2;
  private loudMs = 0;
  private quietMs = 0;
  private lengthMs = 0;
  speaking = false;

  /** Feed one block of audio: its level (RMS, 0 to 1), its length, and whether the agent is audible. */
  push(rms: number, ms: number, agentAudible: boolean): VadEvent {
    if (this.speaking) return this.inSpeech(rms, ms);

    let threshold = Math.max(FLOOR, this.noise * 3);
    if (agentAudible) {
      this.echoMs += ms;
      if (this.echoMs <= ECHO_LEARN_MS) {
        this.echo = Math.max(this.echo, rms);
        return null;
      }
      threshold = Math.max(threshold, this.echo * this.echoFactor);
    } else {
      this.echoMs = 0;
      this.echo = 0;
    }

    if (rms < threshold) {
      this.loudMs = Math.max(0, this.loudMs - ms);
      if (!agentAudible) this.noise += (rms - this.noise) * (rms < this.noise ? 0.2 : 0.02);
      return null;
    }
    this.loudMs += ms;
    if (this.loudMs < (agentAudible ? INTERRUPT_MS : START_MS)) return null;
    this.speaking = true;
    this.quietMs = 0;
    this.lengthMs = this.loudMs;
    this.loudMs = 0;
    return "start";
  }

  private inSpeech(rms: number, ms: number): VadEvent {
    this.lengthMs += ms;
    this.quietMs = rms < Math.max(FLOOR * 0.7, this.noise * 2) ? this.quietMs + ms : 0;
    const tooLong = this.lengthMs >= MAX_MS;
    if (this.quietMs < END_MS && !tooLong) return null;
    if (tooLong) this.noise = Math.max(this.noise, rms); // steady background noise, not speech
    this.speaking = false;
    this.echoMs = 0;
    this.echo = 0;
    return "end";
  }

  /** That "interruption" was the agent's own voice: be harder to interrupt from now on. */
  falseAlarm(): void {
    this.echoFactor = Math.min(6, this.echoFactor * 1.5);
  }
}

const WAV_RATE = 16_000;

/** Mono 16 kHz 16-bit WAV, the format speech recognition wants (and small to upload). */
export function encodeWav(samples: Float32Array, rate: number): Blob {
  const ratio = rate / WAV_RATE;
  const length = Math.floor(samples.length / ratio);
  const view = new DataView(new ArrayBuffer(44 + length * 2));
  const ascii = (at: number, s: string) => [...s].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  ascii(0, "RIFF");
  view.setUint32(4, 36 + length * 2, true);
  ascii(8, "WAVEfmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, WAV_RATE, true);
  view.setUint32(28, WAV_RATE * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  ascii(36, "data");
  view.setUint32(40, length * 2, true);
  for (let i = 0; i < length; i++) {
    const from = Math.floor(i * ratio);
    const to = Math.max(from + 1, Math.floor((i + 1) * ratio));
    let sum = 0;
    for (let j = from; j < to; j++) sum += samples[j];
    const v = Math.max(-1, Math.min(1, sum / (to - from)));
    view.setInt16(44 + i * 2, v * 0x7fff, true);
  }
  return new Blob([view], { type: "audio/wav" });
}
