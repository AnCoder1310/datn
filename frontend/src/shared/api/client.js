import { httpErrorMessage, networkErrorMessage } from './errors.js';

const API_BASE = '/api/v1';
export const SESSION_REJECTED_EVENT = 'ai-sale:session-rejected';

export class ApiError extends Error {
  constructor(message, status = 500, detail = null, code = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
    this.code = code;
  }
}

export async function request(endpoint, options = {}) {
  const url = `${API_BASE}${endpoint.startsWith('/') ? endpoint : `/${endpoint}`}`;

  const headers = {
    'Content-Type': 'application/json',
    ...(options.headers || {}),
  };

  const timeoutMs = options.timeout ?? 15000;
  const controller = new AbortController();
  const timer = timeoutMs > 0 ? setTimeout(() => controller.abort(), timeoutMs) : null;

  const callerSignal = options.signal;
  const abortRequest = () => controller.abort();
  if (callerSignal?.aborted) abortRequest();
  else callerSignal?.addEventListener('abort', abortRequest, { once: true });

  try {
    const response = await fetch(url, {
      credentials: 'include',
      ...options,
      headers,
      signal: controller.signal,
    });

    if (!response.ok) {
      const body = await response.text();
      let detail = body || response.statusText;
      let code = null;
      let fromApi = false;
      try {
        const payload = JSON.parse(body);
        detail = payload?.detail || payload?.message || response.statusText;
        code = payload?.code || detail?.code || null;
        fromApi = true;
      } catch {
        // Some proxies return plain-text or HTML errors; those are never shown as they are.
      }
      const message = httpErrorMessage(response.status, fromApi ? detail : null);
      if (response.status === 401 && !url.startsWith(`${API_BASE}/auth/`) && !controller.signal.aborted
          && typeof window !== 'undefined') {
        window.dispatchEvent(new Event(SESSION_REJECTED_EVENT));
      }
      throw new ApiError(message, response.status, detail, code);
    }

    if (response.status === 204) {
      return null;
    }

    return await response.json();
  } catch (error) {
    if (error instanceof ApiError) {
      throw error;
    }
    if (callerSignal?.aborted) throw error;
    if (error instanceof SyntaxError) {
      throw new ApiError('Máy chủ trả về dữ liệu không đọc được. Vui lòng thử lại.', 0, error.message, 'invalid_response');
    }
    const isTimeout = controller.signal.aborted;
    // `detail` keeps the browser's own text ("Failed to fetch", …) for debugging; people see Vietnamese.
    throw new ApiError(networkErrorMessage({ timedOut: isTimeout }), 0, error.message, isTimeout ? 'timeout' : 'network');
  } finally {
    callerSignal?.removeEventListener('abort', abortRequest);
    if (timer !== null) clearTimeout(timer);
  }
}
