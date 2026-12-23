// SPDX-License-Identifier: MIT
// Any audio the browser can decode -> 8 kHz mono 16-bit WAV, which is what the speech codecs take.
export async function toWav8k(blob: Blob, maxS: number): Promise<Blob> {
  const a = await new OfflineAudioContext(1, 1, 8000).decodeAudioData(await blob.arrayBuffer());   // decoding resamples to 8 kHz
  const n = Math.min(a.length, Math.floor(maxS * 8000)), ch = Array.from({ length: a.numberOfChannels }, (_, i) => a.getChannelData(i));
  const v = new DataView(new ArrayBuffer(44 + 2 * n));
  const text = (o: number, s: string) => { for (let i = 0; i < 4; i++) v.setUint8(o + i, s.charCodeAt(i)); };
  text(0, 'RIFF'); v.setUint32(4, 36 + 2 * n, true); text(8, 'WAVE'); text(12, 'fmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true);
  v.setUint16(22, 1, true); v.setUint32(24, 8000, true); v.setUint32(28, 16000, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  text(36, 'data'); v.setUint32(40, 2 * n, true);
  for (let i = 0; i < n; i++) {
    const x = ch.reduce((s, c) => s + c[i], 0) / ch.length;
    v.setInt16(44 + 2 * i, Math.round(32767 * Math.max(-1, Math.min(1, x))), true);
  }
  return new Blob([v.buffer], { type: 'audio/wav' });
}
