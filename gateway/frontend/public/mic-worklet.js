// SPDX-License-Identifier: MIT
// Microphone audio at the browser's rate -> blocks of 320 samples (40 ms) of 16-bit PCM at 8 kHz. The page puts a low-pass in front.
class Mic extends AudioWorkletProcessor {
  constructor() { super(); this.step = sampleRate / 8000; this.at = 0; this.last = 0; this.out = new Int16Array(320); this.n = 0; }
  process(inputs) {
    const x = inputs[0] && inputs[0][0];
    if (!x) return true;
    while (this.at < x.length) {
      const i = Math.floor(this.at), f = this.at - i, a = i > 0 ? x[i - 1] : this.last;
      this.out[this.n++] = Math.max(-1, Math.min(1, a + (x[i] - a) * f)) * 32767;
      if (this.n === 320) { this.port.postMessage(this.out.buffer, [this.out.buffer]); this.out = new Int16Array(320); this.n = 0; }
      this.at += this.step;
    }
    this.at -= x.length; this.last = x[x.length - 1];
    return true;
  }
}
registerProcessor('m17-mic', Mic);
