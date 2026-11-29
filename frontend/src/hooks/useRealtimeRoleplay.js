import { useEffect, useRef, useState } from 'react';
import { practiceApi } from '../api/practiceApi';
import { attachPracticeMicrophone, encodePracticeAudio } from './localPracticeMedia';
import microphoneWorklet from './practiceMicrophone.worklet.js?url&no-inline';

const initial = { status: 'idle', error: '', model: '', messages: [], incomplete: false };
const ended = new Set(['ended', 'disconnected']);

export function closeRealtimeMedia(call, audio) {
  clearTimeout(call.connectionTimeout);
  call.events?.close();
  call.stream?.getTracks().forEach((track) => track.stop());
  call.processor?.disconnect();
  if (call.context && call.context.state !== 'closed') void call.context.close().catch(() => {});
  if (call.peer) {
    call.peer.onconnectionstatechange = null;
    call.peer.ontrack = null;
    call.peer.close();
  }
  if (audio) {
    audio.onended = null;
    audio.pause();
    audio.srcObject = null;
    if (call.local) {
      audio.onerror = null;
      audio.removeAttribute('src');
      audio.load?.();
    }
  }
}

export function microphoneConstraints(deviceId) {
  return { audio: {
    echoCancellation: true, noiseSuppression: true, autoGainControl: true,
    ...(deviceId && { deviceId: { exact: deviceId } }),
  } };
}

function microphoneError(error) {
  if (error.name === 'NotAllowedError' || error.name === 'SecurityError') return 'Bạn chưa cấp quyền dùng mic. Hãy cho phép mic trong trình duyệt và thử lại.';
  if (error.name === 'NotFoundError' || error.name === 'OverconstrainedError') return 'Không tìm thấy mic đã chọn. Hãy chọn thiết bị khác.';
  if (error.name === 'NotReadableError') return 'Không mở được mic. Hãy kiểm tra thiết bị và các ứng dụng đang dùng mic.';
  return error.message || 'Không kết nối được cuộc gọi. Vui lòng thử lại.';
}

export function useRealtimeRoleplay(sessionId, audioRef, onCallClosed) {
  const [state, setState] = useState(initial);
  const [muted, setMuted] = useState(false);
  const [audioEnabled, setAudioEnabled] = useState(true);
  const [devices, setDevices] = useState([]);
  const [deviceId, setDeviceId] = useState('');
  const [speakers, setSpeakers] = useState([]);
  const [speakerId, setSpeakerId] = useState('');
  const callRef = useRef(null);
  const mounted = useRef(false);
  const closedCallback = useRef(onCallClosed);
  useEffect(() => { closedCallback.current = onCallClosed; }, [onCallClosed]);

  useEffect(() => {
    mounted.current = true;
    const audio = audioRef.current;
    return () => {
      mounted.current = false;
      const call = callRef.current;
      if (!call) return;
      callRef.current = null;
      closeRealtimeMedia(call, audio);
      if (call.id) void practiceApi.stopRealtime(sessionId, call.id).catch(() => {});
    };
  }, [audioRef, sessionId]);

  function close(call, snapshot) {
    if (callRef.current !== call) return;
    callRef.current = null;
    closeRealtimeMedia(call, audioRef.current);
    setState((previous) => ({ ...previous, ...snapshot, open: false, micLevel: 0 }));
    if (call.id) void closedCallback.current?.(snapshot);
  }

  function listenLocally(call) {
    if (callRef.current !== call || call.stopping) return;
    call.playing = false;
    if (call.termination && call.termination !== 'active') {
      void stop().catch(() => {});
      return;
    }
    call.processor.port.postMessage(!call.microphoneMuted);
    setState((previous) => ({ ...previous, status: 'listening', micLevel: 0 }));
  }

  function releaseLocalPlayback(call) {
    const audio = audioRef.current;
    if (audio) {
      audio.onended = null;
      audio.onerror = null;
      audio.pause();
      audio.removeAttribute('src');
      audio.load();
    }
    call.playing = false;
  }

  function handleLocalCapture(call, data) {
    if (data.type === 'flushed') {
      call.flushDone?.();
      return;
    }
    if (data.type === 'utterance') {
      const task = localMicrophoneMessage(call, data);
      call.pendingTurn = task;
      void task.finally(() => { if (call.pendingTurn === task) call.pendingTurn = null; });
      return;
    }
    void localMicrophoneMessage(call, data);
  }

  async function localMicrophoneMessage(call, { type, samples, rate, level }) {
    if (callRef.current !== call || (call.stopping && !call.draining) || call.microphoneMuted) return;
    if (type === 'level') {
      setState((previous) => ({ ...previous, micLevel: level }));
      return;
    }
    if (type !== 'utterance') {
      if (!call.stopping) setState((previous) => ({
        ...previous,
        status: type === 'speaking' ? 'advisor_speaking' : 'listening',
        error: type === 'speaking' ? '' : previous.error,
      }));
      return;
    }
    call.processing = true;
    if (!call.stopping) setState((previous) => ({ ...previous, status: 'thinking', error: '', micLevel: 0 }));
    try {
      const { audio: speech, speech_id: speechId, ...snapshot } = await practiceApi.localCallTurn(
        sessionId, call.id, encodePracticeAudio(samples, rate),
      );
      if (callRef.current !== call || call.stopping) return;
      call.termination = snapshot.termination_status;
      const audio = audioRef.current;
      call.playing = Boolean((speechId || speech) && audio && call.outputEnabled);
      setState((previous) => ({ ...previous, ...snapshot, status: call.playing ? 'customer_speaking' : 'listening' }));
      if (call.playing) {
        audio.src = speechId ? practiceApi.localSpeechUrl(sessionId, call.id, speechId) : `data:audio/wav;base64,${speech}`;
        audio.muted = false;
        audio.onended = () => listenLocally(call);
        const playbackFailed = () => {
          if (callRef.current !== call || call.stopping || !call.playing) return;
          releaseLocalPlayback(call);
          setState((previous) => ({ ...previous, error: 'Chưa phát được giọng khách AI. Bạn vẫn có thể đọc bản chép.' }));
          listenLocally(call);
        };
        audio.onerror = playbackFailed;
        try {
          await audio.play();
        } catch {
          playbackFailed();
        }
      }
    } catch (error) {
      if (callRef.current === call) setState((previous) => ({ ...previous, error: error.message }));
    } finally {
      call.processing = false;
      if (!call.playing) listenLocally(call);
    }
  }

  async function startLocal(call, stream, isCurrent) {
    const Context = globalThis.AudioContext;
    if (!Context || !globalThis.AudioWorkletNode) throw new Error('Trình duyệt cần hỗ trợ AudioWorklet để gọi thoại cục bộ.');
    call.local = true;
    call.context = new Context({ sampleRate: 16000 });
    await call.context.audioWorklet.addModule(microphoneWorklet);
    await call.context.resume();
    if (!isCurrent()) return;
    call.processor = await attachPracticeMicrophone(call.context, stream, (data) => handleLocalCapture(call, data));
    if (!isCurrent()) { call.processor.disconnect(); return; }
    const result = await practiceApi.startLocalCall(sessionId);
    if (!isCurrent()) {
      void practiceApi.stopRealtime(sessionId, result.call_id).catch(() => {});
      return;
    }
    call.id = result.call_id;
    call.events = practiceApi.realtimeEvents(sessionId, call.id);
    call.events.onmessage = ({ data }) => {
      if (!isCurrent() || call.stopping) return;
      try {
        const snapshot = JSON.parse(data);
        if (ended.has(snapshot.status)) close(call, snapshot);
        else if (snapshot.recognized || snapshot.messages.length || snapshot.error) {
          setState((previous) => ({
            ...previous,
            messages: snapshot.messages.length ? snapshot.messages : previous.messages,
            recognized: snapshot.recognized,
            turns: snapshot.turns,
            error: snapshot.error || previous.error,
          }));
        }
      } catch {
        void stop(true).catch(() => {});
      }
    };
    call.events.onerror = () => { if (isCurrent() && !call.stopping) void stop(true).catch(() => {}); };
    const track = stream.getAudioTracks()[0];
    track.onended = () => { if (isCurrent() && !call.stopping) void stop(true).catch(() => {}); };
    track.enabled = !call.microphoneMuted;
    setState((previous) => ({ ...previous, model: result.model, transport: 'local' }));
    listenLocally(call);
    const devices = await navigator.mediaDevices.enumerateDevices().catch(() => []);
    if (!isCurrent()) return;
    setDevices(devices.filter((device) => device.kind === 'audioinput'));
    if (typeof audioRef.current?.setSinkId === 'function') {
      setSpeakers(devices.filter((device) => device.kind === 'audiooutput'));
    }
  }

  async function stop(disconnected = false) {
    const call = callRef.current;
    if (!call) return;
    if (call.stopping) return call.stopping;
    if (!call.local) call.stream?.getAudioTracks().forEach((track) => { track.enabled = false; });
    audioRef.current?.pause();
    setState((previous) => ({ ...previous, status: 'stopping' }));
    if (!call.id) {
      close(call, { status: 'ended' });
      return;
    }
    call.stopping = (async () => {
      let snapshot;
      try {
        if (call.local) {
          call.draining = true;
          if (call.processor && !call.microphoneMuted && !call.pendingTurn && !call.playing) {
            await new Promise((resolve) => {
              const timer = setTimeout(() => call.flushDone?.(), 500);
              call.flushDone = () => {
                clearTimeout(timer);
                call.flushDone = null;
                resolve();
              };
              call.processor.port.postMessage('flush');
            });
          }
          call.processor?.port.postMessage(false);
          call.stream?.getAudioTracks().forEach((track) => { track.enabled = false; });
          await call.pendingTurn;
          call.draining = false;
        }
        snapshot = await practiceApi.stopRealtime(sessionId, call.id);
      } catch (error) {
        if (error.status !== 404) {
          closeRealtimeMedia(call, audioRef.current);
          call.stopping = null;
          setState((previous) => ({
            ...previous, status: 'disconnected',
            error: 'Mất kết nối khi lưu bản chép. Hãy thử kết nối lại hoặc bấm kết thúc cuộc gọi lần nữa.',
          }));
          throw error;
        }
      }
      const status = disconnected ? 'disconnected' : 'ended';
      close(call, { ...snapshot, status });
      if (snapshot?.incomplete) {
        throw Object.assign(new Error('Bản chép lời chưa hoàn tất. Hệ thống chưa thể chấm điểm phiên này.'), { code: 'realtime_transcript_incomplete' });
      }
    })();
    return call.stopping;
  }

  async function start() {
    if (callRef.current) {
      if (state.status !== 'disconnected') return;
      try { await stop(true); } catch { return; }
      if (callRef.current) return;
    }
    if (!globalThis.EventSource || !navigator.mediaDevices?.getUserMedia) {
      setState((previous) => ({ ...previous, status: 'error', error: 'Hãy mở trang qua HTTPS hoặc localhost để sử dụng mic.' }));
      return;
    }
    const call = { microphoneMuted: muted, outputEnabled: audioEnabled };
    callRef.current = call;
    setState({ ...initial, status: ['error', 'disconnected'].includes(state.status) ? 'reconnecting' : 'connecting', open: true });
    const isCurrent = () => mounted.current && callRef.current === call;
    try {
      const availability = await practiceApi.realtimeAvailability(sessionId);
      if (!isCurrent()) return;
      if (!availability.available) {
        close(call, { status: 'unavailable', error: availability.message });
        return;
      }
      const stream = await navigator.mediaDevices.getUserMedia(microphoneConstraints(deviceId));
      if (!isCurrent()) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      call.stream = stream;
      const track = stream.getAudioTracks()[0];
      if (!track) throw new DOMException('', 'NotFoundError');
      track.enabled = false;
      if (availability.transport === 'local') {
        await startLocal(call, stream, isCurrent);
        return;
      }
      if (!globalThis.RTCPeerConnection) throw new Error('Trình duyệt chưa hỗ trợ gọi thoại WebRTC.');
      const peer = new RTCPeerConnection();
      call.peer = peer;
      call.sender = peer.addTrack(track, stream);
      track.onended = () => { if (isCurrent() && !call.stopping) void stop(true).catch(() => {}); };
      peer.ontrack = ({ streams, track: incoming }) => {
        if (!isCurrent() || !audioRef.current) return;
        const audio = audioRef.current;
        audio.srcObject = streams[0] || new MediaStream([incoming]);
        audio.muted = !call.outputEnabled;
        if (call.outputEnabled) void audio.play().catch(() => {
          if (isCurrent()) {
            call.outputEnabled = false;
            setAudioEnabled(false);
          }
        });
      };
      peer.onconnectionstatechange = () => {
        if (!isCurrent() || call.stopping) return;
        if (peer.connectionState === 'connected') {
          clearTimeout(call.connectionTimeout);
          call.stream.getAudioTracks().forEach((input) => { input.enabled = !call.microphoneMuted; });
          setState((previous) => ({
            ...previous,
            status: ['connecting', 'reconnecting'].includes(previous.status) ? 'listening' : previous.status,
          }));
        } else if (['failed', 'disconnected', 'closed'].includes(peer.connectionState)) {
          void stop(true).catch(() => {});
        }
      };
      const offer = await peer.createOffer();
      await peer.setLocalDescription(offer);
      if (!isCurrent()) return;
      const result = await practiceApi.startRealtime(sessionId, peer.localDescription.sdp);
      if (!isCurrent()) {
        void practiceApi.stopRealtime(sessionId, result.call_id).catch(() => {});
        return;
      }
      call.id = result.call_id;
      setState((previous) => ({ ...previous, model: result.model }));
      call.events = practiceApi.realtimeEvents(sessionId, call.id);
      call.events.onmessage = ({ data }) => {
        if (!isCurrent() || call.stopping) return;
        try {
          const snapshot = JSON.parse(data);
          if (ended.has(snapshot.status)) close(call, snapshot);
          else setState((previous) => ({
            ...previous, ...snapshot, open: true,
            status: peer.connectionState === 'connected' ? snapshot.status : previous.status,
          }));
        } catch {
          void stop(true).catch(() => {});
        }
      };
      call.events.onerror = () => { if (isCurrent() && !call.stopping) void stop(true).catch(() => {}); };
      call.connectionTimeout = setTimeout(() => { if (isCurrent()) void stop(true).catch(() => {}); }, 16000);
      await peer.setRemoteDescription({ type: 'answer', sdp: result.sdp });
      const available = await navigator.mediaDevices.enumerateDevices().catch(() => []);
      if (isCurrent()) {
        setDevices(available.filter((device) => device.kind === 'audioinput'));
        if (typeof audioRef.current?.setSinkId === 'function') {
          setSpeakers(available.filter((device) => device.kind === 'audiooutput'));
        }
      }
    } catch (error) {
      if (!isCurrent()) return;
      const detail = microphoneError(error);
      if (call.id) {
        try { await stop(true); } catch { /* Keep the saved transcript and the retry control. */ }
        if (mounted.current) setState((previous) => ({ ...previous, error: detail }));
      } else close(call, { status: 'error', error: detail });
    }
  }

  function toggleMicrophone() {
    const next = !muted;
    setMuted(next);
    const call = callRef.current;
    if (!call) return;
    call.microphoneMuted = next;
    if (call.local && !call.stopping) {
      call.stream.getAudioTracks().forEach((track) => { track.enabled = !next; });
      if (!call.processing && !call.playing) listenLocally(call);
    } else if (call.peer?.connectionState === 'connected' && !call.stopping) {
      call.stream.getAudioTracks().forEach((track) => { track.enabled = !next; });
    }
  }

  async function toggleAudio() {
    const next = !audioEnabled;
    const audio = audioRef.current;
    if (audio) {
      audio.muted = !next;
      if (next && audio.srcObject) {
        try { await audio.play(); } catch {
          setState((previous) => ({ ...previous, error: 'Trình duyệt đang chặn phát âm thanh. Hãy kiểm tra quyền phát âm thanh.' }));
          return;
        }
      }
    }
    if (callRef.current) callRef.current.outputEnabled = next;
    setAudioEnabled(next);
    const call = callRef.current;
    if (call?.local && call.playing && !next) {
      releaseLocalPlayback(call);
      listenLocally(call);
    }
  }

  async function chooseDevice(next) {
    const call = callRef.current;
    if (!call?.sender && !call?.local) {
      setDeviceId(next);
      return;
    }
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia(microphoneConstraints(next));
      if (callRef.current !== call || call.stopping) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      const track = stream.getAudioTracks()[0];
      track.enabled = !call.microphoneMuted;
      if (call.local) {
        const processor = await attachPracticeMicrophone(call.context, stream, (data) => handleLocalCapture(call, data));
        if (callRef.current !== call || call.stopping) {
          processor.disconnect();
          stream.getTracks().forEach((input) => input.stop());
          return;
        }
        call.processor.disconnect();
        call.processor = processor;
        if (!call.processing && !call.playing) listenLocally(call);
      } else await call.sender.replaceTrack(track);
      call.stream.getTracks().forEach((input) => input.stop());
      call.stream = stream;
      track.onended = () => { if (callRef.current === call && !call.stopping) void stop(true).catch(() => {}); };
      setDeviceId(next);
    } catch (error) {
      stream?.getTracks().forEach((track) => track.stop());
      setState((previous) => ({ ...previous, error: microphoneError(error) }));
    }
  }

  async function interrupt() {
    const call = callRef.current;
    if (!call?.id || call.stopping) return;
    if (call.local) {
      if (call.playing) {
        releaseLocalPlayback(call);
        listenLocally(call);
      }
      return;
    }
    try { await practiceApi.interruptRealtime(sessionId, call.id); } catch (error) {
      setState((previous) => ({ ...previous, error: error.message }));
    }
  }

  async function chooseSpeaker(next) {
    try {
      await audioRef.current.setSinkId(next);
      setSpeakerId(next);
    } catch {
      setState((previous) => ({ ...previous, error: 'Không chuyển được thiết bị phát âm thanh. Hãy thử chọn loa khác.' }));
    }
  }

  return { ...state, muted, audioEnabled, devices, deviceId, speakers, speakerId,
    start, stop, toggleMicrophone, toggleAudio, chooseDevice, chooseSpeaker, interrupt };
}
