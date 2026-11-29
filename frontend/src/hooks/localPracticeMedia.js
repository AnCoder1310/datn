export async function attachPracticeMicrophone(context, stream, onMessage) {
  const source = context.createMediaStreamSource(stream);
  const processor = new AudioWorkletNode(context, 'practice-microphone', {
    outputChannelCount: [1],
    channelCount: 1,
    channelCountMode: 'explicit',
  });
  const silent = context.createGain();
  silent.gain.value = 0;
  processor.port.onmessage = ({ data }) => onMessage(data);
  source.connect(processor);
  // Keep capture in the rendered audio graph, including on Safari.
  processor.connect(silent).connect(context.destination);
  return {
    port: processor.port,
    disconnect() {
      processor.port.onmessage = null;
      source.disconnect();
      processor.disconnect();
      silent.disconnect();
    },
  };
}

export function encodePracticeAudio(samples, sampleRate) {
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const data = new DataView(buffer);
  const put = (offset, value) => {
    [...value].forEach((letter, index) => data.setUint8(offset + index, letter.charCodeAt(0)));
  };
  put(0, 'RIFF');
  data.setUint32(4, buffer.byteLength - 8, true);
  put(8, 'WAVE');
  put(12, 'fmt ');
  data.setUint32(16, 16, true);
  data.setUint16(20, 1, true);
  data.setUint16(22, 1, true);
  data.setUint32(24, sampleRate, true);
  data.setUint32(28, sampleRate * 2, true);
  data.setUint16(32, 2, true);
  data.setUint16(34, 16, true);
  put(36, 'data');
  data.setUint32(40, samples.length * 2, true);
  samples.forEach((sample, index) => {
    const clipped = Math.max(-1, Math.min(1, sample));
    data.setInt16(44 + index * 2, clipped * (clipped < 0 ? 32768 : 32767), true);
  });
  return new Blob([buffer], { type: 'audio/wav' });
}
