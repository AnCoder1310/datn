import { ApiError, request } from '../../../shared/api/client';
import { networkErrorMessage } from '../../../shared/api/errors';
import { scenarioApi } from '../../../shared/api/scenarioApi';

async function voiceRequest(path, options = {}, responseType = 'json') {
  let response;
  try {
    response = await fetch(`/api/v1${path}`, { credentials: 'include', ...options });
  } catch (error) {
    throw new ApiError(networkErrorMessage(), 0, error.message, 'network');
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    const detail = typeof payload.detail === 'string' ? payload.detail : 'Dịch vụ giọng nói chưa sẵn sàng. Vui lòng thử lại.';
    throw new ApiError(detail, response.status, detail, payload.code || null);
  }
  return responseType === 'blob' ? response.blob() : response.json();
}

export const practiceApi = {
  getTrainingPlans: () => request('/practice/training-plans'),
  realtimeAvailability(sessionId) {
    return request(`/practice/${encodeURIComponent(sessionId)}/realtime`, { method: 'GET' });
  },

  startRealtime(sessionId, sdp) {
    return request(`/practice/${encodeURIComponent(sessionId)}/realtime`, {
      method: 'POST', body: JSON.stringify({ sdp }), timeout: 55000,
    });
  },

  startLocalCall(sessionId) {
    return request(`/practice/${encodeURIComponent(sessionId)}/realtime`, {
      method: 'POST', body: JSON.stringify({ transport: 'local' }),
    });
  },

  localCallTurn(sessionId, callId, wav) {
    return request(`/practice/${encodeURIComponent(sessionId)}/realtime/${encodeURIComponent(callId)}/turn`, {
      method: 'POST', headers: { 'Content-Type': 'audio/wav' }, body: wav, timeout: 205000,
    });
  },

  localSpeechUrl(sessionId, callId, speechId) {
    return `/api/v1/practice/${encodeURIComponent(sessionId)}/realtime/${encodeURIComponent(callId)}/speech/${encodeURIComponent(speechId)}`;
  },

  realtimeEvents(sessionId, callId) {
    return new EventSource(`/api/v1/practice/${encodeURIComponent(sessionId)}/realtime/${encodeURIComponent(callId)}/events`);
  },

  stopRealtime(sessionId, callId) {
    return request(`/practice/${encodeURIComponent(sessionId)}/realtime/${encodeURIComponent(callId)}/stop`, {
      method: 'POST', timeout: 205000, keepalive: true,
    });
  },

  interruptRealtime(sessionId, callId) {
    return request(`/practice/${encodeURIComponent(sessionId)}/realtime/${encodeURIComponent(callId)}/interrupt`, { method: 'POST' });
  },

  getScenarios: scenarioApi.getScenarios,

  async startSession(scenarioId, assignmentId = null) {
    return request('/practice/sessions', {
      method: 'POST',
      body: JSON.stringify({ scenario_id: scenarioId, ...(assignmentId ? { assignment_id: assignmentId } : {}) }),
      timeout: 20000,
    });
  },

  async startTargeted(sessionId, requestId) {
    return request(`/practice/${encodeURIComponent(sessionId)}/targeted`, {
      method: 'POST',
      body: JSON.stringify({ request_id: requestId }),
      timeout: 20000,
    });
  },

  async getAssignments() {
    return request('/practice/assignments', { timeout: 15000 });
  },

  async sendMessage(sessionId, message) {
    return request(`/practice/${encodeURIComponent(sessionId)}/message`, {
      method: 'POST',
      body: JSON.stringify({ message: message.trim() }),
      timeout: 30000,
    });
  },

  async transcribeVoice(sessionId, audioBlob, durationSeconds) {
    const query = `duration_seconds=${encodeURIComponent(durationSeconds)}`;
    return voiceRequest(`/practice/${encodeURIComponent(sessionId)}/voice/transcribe?${query}`, {
      method: 'POST',
      headers: { 'Content-Type': audioBlob.type || 'audio/webm' },
      body: audioBlob,
    });
  },

  async customerSpeech(sessionId, messageId, gender) {
    return voiceRequest(`/practice/${encodeURIComponent(sessionId)}/voice/speech`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message_id: messageId, gender }),
    }, 'blob');
  },

  async retryCustomerReply(sessionId) {
    return request(`/practice/${encodeURIComponent(sessionId)}/retry-reply`, {
      method: 'POST',
      timeout: 30000,
    });
  },

  async finishSession(sessionId) {
    return request(`/practice/${encodeURIComponent(sessionId)}/finish`, {
      method: 'POST',
      timeout: 180000,
    });
  },

  async getResult(sessionId) {
    return request(`/practice/${encodeURIComponent(sessionId)}/result`, {
      method: 'GET',
      timeout: 20000,
    });
  },

  async getSession(sessionId) {
    return request(`/practice/${encodeURIComponent(sessionId)}`, {
      method: 'GET',
      timeout: 15000,
    });
  },

  async getHistory(scenarioId = null) {
    const query = scenarioId ? `?scenario_id=${encodeURIComponent(scenarioId)}` : '';
    return request(`/practice/history${query}`, { method: 'GET', timeout: 15000 });
  },

  async getProgress() {
    return request('/practice/progress', { method: 'GET', timeout: 15000 });
  },

  async getAttempt(sessionId) {
    return request(`/practice/${encodeURIComponent(sessionId)}/attempt`, { method: 'GET', timeout: 15000 });
  },
};
