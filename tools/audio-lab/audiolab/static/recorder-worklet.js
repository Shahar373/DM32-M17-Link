// SPDX-License-Identifier: MIT
// Collects microphone samples into fixed blocks and posts them to the page (no network, no storage here).
class Collector extends AudioWorkletProcessor {
  constructor(opts) {
    super();
    this.block = (opts && opts.processorOptions && opts.processorOptions.block) || 1024;
    this.buf = new Float32Array(this.block);
    this.n = 0;
  }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (ch) {
      for (let i = 0; i < ch.length; i++) {
        this.buf[this.n++] = ch[i];
        if (this.n === this.block) { this.port.postMessage(this.buf.slice(0)); this.n = 0; }
      }
    }
    return true;
  }
}
registerProcessor("collector", Collector);
