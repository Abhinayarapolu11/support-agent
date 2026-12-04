// Audio level helpers for the waveform. Input is unsigned 8-bit samples (centre 128).

export function computeRms(samples: Uint8Array): number {
  if (samples.length === 0) return 0;
  let sum = 0;
  for (const v of samples) {
    const x = (v - 128) / 128;
    sum += x * x;
  }
  return Math.sqrt(sum / samples.length);
}

export function toBars(samples: Uint8Array, n: number): number[] {
  const bars: number[] = [];
  const size = Math.max(1, Math.floor(samples.length / n));
  for (let i = 0; i < n; i++) {
    const slice = samples.subarray(i * size, Math.min(samples.length, (i + 1) * size));
    bars.push(Math.min(1, Math.max(0, computeRms(slice))));
  }
  return bars;
}
