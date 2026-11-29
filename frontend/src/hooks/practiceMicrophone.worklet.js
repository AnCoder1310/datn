/* global AudioWorkletProcessor, registerProcessor, sampleRate */
class PracticeMicrophone extends AudioWorkletProcessor {
  constructor() {
    super();
    this.enabled = false;
    this.noiseFloor = 0.000002;
    this.meterFrames = 0;
    this.reset();
    this.port.onmessage = ({ data }) => {
      if (data === 'flush') {
        const sent = this.enabled && this.total > 0 && this.sendUtterance();
        this.enabled = false;
        this.reset();
        this.port.postMessage({ type: 'flushed', sent });
        return;
      }
      this.enabled = data === true;
      this.reset();
    };
  }

  reset() {
    this.preroll = [];
    this.frames = [];
    this.total = 0;
    this.loud = 0;
    this.quiet = 0;
    this.speech = 0;
  }

  sendUtterance() {
    if (this.speech < sampleRate * 0.14) return false;
    const samples = new Float32Array(this.total);
    let cursor = 0;
    for (const frame of this.frames) {
      samples.set(frame, cursor);
      cursor += frame.length;
    }
    this.enabled = false;
    this.port.postMessage({ type: 'utterance', samples, rate: sampleRate }, [samples.buffer]);
    return true;
  }

  process(inputs) {
    const input = inputs[0]?.[0];
    if (!this.enabled || !input?.length) return true;
    const power = input.reduce((sum, sample) => sum + sample * sample, 0) / input.length;
    const speaking = power >= Math.max(0.000009, Math.min(0.00012, this.noiseFloor * 4));
    if (!speaking && !this.total) this.noiseFloor += (power - this.noiseFloor) * 0.04;
    this.meterFrames += input.length;
    if (this.meterFrames >= sampleRate * 0.12) {
      this.meterFrames = 0;
      this.port.postMessage({ type: 'level', level: Math.min(1, Math.sqrt(power) * 12) });
    }
    if (!this.total) {
      this.preroll.push(new Float32Array(input));
      if (this.preroll.length > Math.ceil(sampleRate * 0.25 / input.length)) this.preroll.shift();
      this.loud = speaking ? this.loud + input.length : Math.max(0, this.loud - input.length);
      if (this.loud >= sampleRate * 0.065) {
        this.frames = this.preroll;
        this.total = this.frames.reduce((sum, frame) => sum + frame.length, 0);
        this.speech = this.loud;
        this.port.postMessage({ type: 'speaking' });
      }
      return true;
    }
    this.frames.push(new Float32Array(input));
    this.total += input.length;
    this.quiet = speaking ? 0 : this.quiet + input.length;
    if (speaking) this.speech += input.length;
    if (this.quiet >= sampleRate * 0.75 || this.total >= sampleRate * 24) {
      if (!this.sendUtterance()) {
        this.port.postMessage({ type: 'quiet' });
      }
      this.reset();
    }
    return true;
  }
}
registerProcessor('practice-microphone', PracticeMicrophone);
