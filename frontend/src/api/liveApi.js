import { request } from './client.js';

const chat = (id) => `/live/chat/${encodeURIComponent(id)}`;
export const liveApi = {
  chatHome: () => request('/live/chat'),
  messages: (id, before) => request(chat(id) + (before ? `?before_seq=${before}` : '')),
  send: (id, content, requestId) => request(chat(id), {
    method: 'POST', body: JSON.stringify({ content, request_id: requestId }),
  }),
  receipt: (id) => request(`${chat(id)}/receipt`),
  acknowledge: (id, seq, read) => request(`${chat(id)}/receipt`, {
    method: 'POST', body: JSON.stringify({ seq, read }),
  }),
  managerSummary: () => request('/live/manager-summary'),
  announce: (values) => request('/live/announce', { method: 'POST', body: JSON.stringify(values) }),
  presence: () => request('/live/presence'),
  notifications: (offset = 0, unreadOnly = false) => request(`/sales-copilot/notifications?limit=30&offset=${offset}&unread_only=${unreadOnly}`),
  unread: () => request('/sales-copilot/notifications/unread-count'),
  notificationPreferences: () => request('/sales-copilot/notification-preferences'),
  saveNotificationPreference: (kind, enabled) => request(`/sales-copilot/notification-preferences/${kind}`, {
    method: 'PUT', body: JSON.stringify({ enabled }),
  }),
  markRead: (id) => request(`/sales-copilot/notifications/${encodeURIComponent(id)}/read`, { method: 'PATCH' }),
  markUnread: (id) => request(`/sales-copilot/notifications/${encodeURIComponent(id)}/unread`, { method: 'PATCH' }),
  markAll: () => request('/sales-copilot/notifications/read-all', { method: 'PATCH' }),
  dismiss: (id) => request(`/sales-copilot/notifications/${id ? encodeURIComponent(id) : 'read'}`, { method: 'DELETE' }),
};
