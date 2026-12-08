import { readFileSync } from 'node:fs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { runInNewContext } from 'node:vm';

const workletCode = readFileSync(new URL('../public/worklets/practiceMicrophone.worklet.js', import.meta.url), 'utf8');

function microphone() {
  let Worklet;
  const events = [];
  runInNewContext(workletCode, {
    sampleRate: 16000,
    AudioWorkletProcessor: class {
      port = { postMessage: (event) => events.push(event) };
    },
    registerProcessor: (_, processor) => { Worklet = processor; },
  });
  const mic = new Worklet();
  mic.port.onmessage({ data: true });
  return {
    events,
    record(value, durationMs) {
      const frame = new Float32Array(128).fill(value);
      for (let i = 0; i < durationMs / 8; i++) mic.process([[frame]]);
    },
    flush() { mic.port.onmessage({ data: 'flush' }); },
  };
}

test('soft input produces a mic level and a complete utterance after a pause', () => {
  const mic = microphone();
  mic.record(0, 200);
  mic.record(0.006, 350);
  mic.record(0, 800);
  assert(mic.events.some((event) => event.type === 'level' && event.level > 0));
  assert(mic.events.some((event) => event.type === 'speaking'));
  assert(mic.events.some((event) => event.type === 'utterance' && event.samples.length > 5000));
});

test('ending while still speaking sends buffered audio before acknowledging the flush', () => {
  const mic = microphone();
  mic.record(0.012, 430);
  mic.flush();
  assert.equal(mic.events.at(-2).type, 'utterance');
  assert.equal(mic.events.at(-1).type, 'flushed');
  assert.equal(mic.events.at(-1).sent, true);
  mic.flush();
  assert.equal(mic.events.at(-1).sent, false);
});

test('flushing a silent mic never creates an utterance', () => {
  const mic = microphone();
  mic.record(0, 1000);
  mic.flush();
  assert.equal(mic.events.at(-1).sent, false);
  assert(!mic.events.some((event) => event.type === 'utterance'));
});
