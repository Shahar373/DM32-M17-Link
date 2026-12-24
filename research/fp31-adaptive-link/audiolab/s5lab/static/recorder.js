// SPDX-License-Identifier: MIT
// Hands the microphone's samples to the page. Nothing is stored or sent from here.
registerProcessor("tap", class extends AudioWorkletProcessor {
  process(inputs) {
    if (inputs[0][0]) this.port.postMessage(inputs[0][0].slice());
    return true;
  }
});
