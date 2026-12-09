/**
 * One place that turns transport and HTTP failures into Vietnamese messages for people.
 *
 * Browser network errors ("Failed to fetch", "Load failed", "NetworkError when attempting to fetch
 * resource") and proxy pages are never shown as they are; the original text stays on the error object
 * (`detail`) for debugging. A clear message from our own API (`{"detail": "..."}`) is kept, because
 * the backend already writes those for the person reading them.
 */
export const NETWORK_MESSAGE = 'Không thể kết nối tới máy chủ. Vui lòng kiểm tra kết nối mạng và thử lại.';
export const TIMEOUT_MESSAGE = 'Kết nối tới máy chủ quá thời gian. Vui lòng thử lại.';

const STATUS_MESSAGES = {
  400: 'Yêu cầu chưa hợp lệ. Vui lòng kiểm tra lại thông tin.',
  401: 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.',
  403: 'Bạn không có quyền thực hiện thao tác này.',
  404: 'Không tìm thấy dữ liệu yêu cầu.',
  408: TIMEOUT_MESSAGE,
  409: 'Dữ liệu vừa được thay đổi. Vui lòng tải lại rồi thử lại.',
  413: 'Dữ liệu gửi lên quá lớn.',
  422: 'Dữ liệu gửi lên chưa hợp lệ. Vui lòng kiểm tra lại thông tin.',
  429: 'Bạn thao tác quá nhanh. Vui lòng thử lại sau ít phút.',
  500: 'Máy chủ gặp sự cố. Vui lòng thử lại sau.',
  502: 'Máy chủ tạm thời không khả dụng. Vui lòng thử lại sau.',
  503: 'Dịch vụ tạm thời không khả dụng. Vui lòng thử lại sau.',
  504: TIMEOUT_MESSAGE,
};

const TECHNICAL = /failed to fetch|load failed|networkerror|network request failed|typeerror|traceback|exception|internal server error|bad gateway|service unavailable|gateway time-?out|<\/?html|<!doctype/i;

export function statusMessage(status) {
  if (STATUS_MESSAGES[status]) return STATUS_MESSAGES[status];
  if (status >= 500) return STATUS_MESSAGES[500];
  if (status >= 400) return STATUS_MESSAGES[400];
  return NETWORK_MESSAGE;
}

/** Message for an HTTP error response. `detail` is FastAPI's `detail`, when the body was our JSON. */
export function httpErrorMessage(status, detail) {
  const text = typeof detail === 'string' ? detail.trim() : (typeof detail?.message === 'string' ? detail.message.trim() : '');
  if (text && text.length <= 300 && !TECHNICAL.test(text)) return text;
  return statusMessage(status);
}

/** Message for a request that never got a response. */
export function networkErrorMessage({ timedOut = false } = {}) {
  return timedOut ? TIMEOUT_MESSAGE : NETWORK_MESSAGE;
}

/** Last line of defence for anything a component is about to show. */
export function userMessage(error, fallback = 'Đã có lỗi xảy ra. Vui lòng thử lại.') {
  const text = typeof error === 'string' ? error : error?.message;
  if (!text) return fallback;
  if (/failed to fetch|load failed|networkerror|network request failed/i.test(text)) return NETWORK_MESSAGE;
  if (TECHNICAL.test(text)) return fallback;
  return text;
}
