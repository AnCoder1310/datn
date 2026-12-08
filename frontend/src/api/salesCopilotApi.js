import { ApiError, request } from './client.js';
import { postCopilotStream } from './copilotStream.js';
import { notifyAgendaChange } from '../components/copilot/agenda/agendaResource.js';

async function mutate(endpoint, options) {
  const result = await request(endpoint, options);
  notifyAgendaChange();
  return result;
}

export const salesCopilotApi = {
  getMyShowrooms() { return request('/sales-copilot/advisor/me/showrooms'); },
  getManagerLeadAttention({ page = 1, pageSize = 25, search = '', sort, filters = {} } = {}) {
    const params = new URLSearchParams({ page: String(page), page_size: String(pageSize) });
    if (search) params.set('q', search);
    if (filters.advisor_id) params.set('advisor_id', filters.advisor_id);
    if (sort?.id) { params.set('sort', sort.id); params.set('order', sort.order); }
    return request(`/sales-copilot/manager/lead-attention?${params}`);
  },
  getAdvisorQualification() { return request('/sales-copilot/manager/advisor-qualification'); },
  transferCustomer(customerId, advisorId, expectedAdvisorId, reason) {
    return request(`/sales-copilot/customers/${customerId}/transfer`, {
      method: 'POST',
      body: JSON.stringify({ advisor_id: advisorId, expected_advisor_id: expectedAdvisorId, reason }),
    });
  },
  getCustomerAppointments() { return request('/sales-copilot/customer/me/appointments'); },
  getCustomerPortal() { return request('/sales-copilot/customer/me/portal'); },
  getCustomerVehicles() { return request('/sales-copilot/customer/me/vehicles'); },
  saveCustomerContact(values) { return mutate('/sales-copilot/customer/me/contact', { method: 'PATCH', body: JSON.stringify(values) }); },
  saveCustomerAvatar(file) { return request('/sales-copilot/customer/me/avatar', file
    ? { method: 'PUT', body: file, headers: { 'Content-Type': file.type } }
    : { method: 'DELETE' }); },
  saveCustomerFavorite(model, saved) { return mutate(`/sales-copilot/customer/me/favorites/${encodeURIComponent(model)}`, { method: saved ? 'PUT' : 'DELETE' }); },
  getCustomerSlots(params) { return request(`/sales-copilot/customer/me/slots?${new URLSearchParams(params)}`); },
  reserveAppointmentSlot(values) {
    return request('/sales-copilot/customer/me/appointment-holds', { method: 'POST', body: JSON.stringify(values) });
  },
  releaseAppointmentHold(id) {
    return request(`/sales-copilot/customer/me/appointment-holds/${encodeURIComponent(id)}`, { method: 'DELETE' });
  },
  getCustomerShowrooms(kind, taskId) {
    const params = new URLSearchParams({ kind });
    if (taskId) params.set('task_id', taskId);
    return request(`/sales-copilot/customer/me/showrooms?${params}`);
  },
  getShowroomAdvisors(id, kind) { return request(`/sales-copilot/customer/me/showrooms/${encodeURIComponent(id)}/advisors?${new URLSearchParams({ kind })}`); },
  bookCustomerAppointment(values) { return mutate('/sales-copilot/customer/me/bookings', { method: 'POST', body: JSON.stringify(values) }); },
  rescheduleCustomerAppointment(id, values) { return mutate(`/sales-copilot/customer/me/bookings/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify(values) }); },
  cancelCustomerAppointment(id) { return mutate(`/sales-copilot/customer/me/bookings/${encodeURIComponent(id)}`, { method: 'DELETE' }); },
  withdrawCustomerRequest(id) { return mutate(`/sales-copilot/customer/me/requests/${encodeURIComponent(id)}`, { method: 'DELETE' }); },
  getIntelligence(id) { return request(`/sales-copilot/customers/${id}/intelligence`); },
  getAnalyzedSource(id, analysis, message) { return request(`/sales-copilot/customers/${id}/analyses/${analysis}/messages/${message}`); },
  historyChat(id, query) { return request(`/sales-copilot/customers/${id}/history-chat`, { method: 'POST', body: JSON.stringify({ query }), timeout: 0 }); },
  reviewProposal(id, proposal, approve, changes) { return mutate(`/sales-copilot/customers/${id}/proposals/${proposal}/review`, { method: 'POST', body: JSON.stringify({ approve, changes }) }); },
  confirmMilestone(id, event, revoke) { return mutate(`/sales-copilot/customers/${id}/milestones/${event}/confirm`, { method: 'POST', body: JSON.stringify({ revoke }) }); },
  getDashboard(params = {}) { return request(`/sales-copilot/dashboard?${new URLSearchParams(params)}`); },
  getCalendar(week) { return request(`/sales-copilot/calendar?week_start=${week}`); },
  createPersonalTask(task) { return mutate('/sales-copilot/tasks', { method: 'POST', body: JSON.stringify(task) }); },
  getTaskOverlaps(params) { return request(`/sales-copilot/tasks/overlaps?${new URLSearchParams(params)}`); },
  checkAppointmentSlot(params) { return request(`/sales-copilot/appointments/check?${new URLSearchParams(params)}`); },
  async getConversations() {
    return request('/sales-copilot/conversations');
  },

  async getConversationDetails(conversationId) {
    return request(`/sales-copilot/conversations/${conversationId}?message_limit=30`);
  },

  async getMessagePage(conversationId, { beforeSeq, sourceMessageId } = {}) {
    const params = new URLSearchParams({ limit: '30' });
    if (beforeSeq) params.set('before_seq', beforeSeq);
    if (sourceMessageId) params.set('source_message_id', sourceMessageId);
    return request(`/sales-copilot/conversations/${conversationId}/messages?${params}`);
  },

  async confirmProfileFact(conversationId, field, value) {
    return mutate(`/sales-copilot/conversations/${conversationId}/profile-fact`, { method: 'PATCH', body: JSON.stringify({ field, value }) });
  },

  async editTask(taskId, changes) {
    return mutate(`/sales-copilot/tasks/${taskId}`, { method: 'PATCH', body: JSON.stringify(changes) });
  },

  async sendMessage(conversationId, content, sender_role = 'sales') {
    return mutate(`/sales-copilot/conversations/${conversationId}/messages`, {
      method: 'POST',
      body: JSON.stringify({ content, sender_role }),
    });
  },

  async submitPublicTestDrive(data) {
    return mutate('/sales-copilot/public/test-drive', {
      method: 'POST',
      body: JSON.stringify(data),
    });
  },
  async getPublicShowrooms() {
    return request('/sales-copilot/public/showrooms');
  },

  async analyzeConversation(conversationId) {
    return mutate(`/sales-copilot/conversations/${conversationId}/analyze`, {
      method: 'POST',
      timeout: 0,
    });
  },

  async getPreferences() {
    return request('/sales-copilot/preferences');
  },

  async updatePreferences(preferences) {
    return request('/sales-copilot/preferences', {
      method: 'PATCH',
      body: JSON.stringify(preferences),
    });
  },

  async generateDraft(conversationId, force = false) {
    return request(`/sales-copilot/conversations/${conversationId}/draft?force=${force}`, {
      method: 'POST',
      timeout: 150000,
    });
  },

  async getSavedDraft(conversationId) {
    return request(`/sales-copilot/conversations/${conversationId}/draft`);
  },

  async createTask(conversationId, task) {
    return mutate(`/sales-copilot/conversations/${conversationId}/tasks`, {
      method: 'POST',
      body: JSON.stringify(task),
    });
  },

  async suggestTasksFromMessage(conversationId, messageId) {
    return request(`/sales-copilot/conversations/${encodeURIComponent(conversationId)}/messages/${encodeURIComponent(messageId)}/suggest-tasks`, {
      method: 'POST',
      timeout: 120000,
    });
  },

  async copilotChat(conversationId, query) {
    return request(`/sales-copilot/conversations/${conversationId}/copilot-chat`, {
      method: 'POST',
      body: JSON.stringify({ query }),
    });
  },

  async copilotChatStream(conversationId, query, callbacks) {
    return postCopilotStream(`/api/v1/sales-copilot/conversations/${encodeURIComponent(conversationId)}/copilot-chat/stream`, { query }, callbacks);
  },

  async getLookupHistory(conversationId, beforeSeq = null, { signal } = {}) {
    const page = beforeSeq ? `?before_seq=${beforeSeq}` : '';
    const timeout = AbortSignal.timeout(45000);
    try {
      return await request(`/sales-copilot/conversations/${encodeURIComponent(conversationId)}/copilot-chat${page}`, {
        signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
        timeout: 0,
      });
    } catch (error) {
      if (timeout.aborted && !signal?.aborted) {
        throw new ApiError('Tải lịch sử quá lâu. Bạn có thể thử tải lại.', 0, null, 'timeout');
      }
      throw error;
    }
  },

  addCustomerNote(conversationId, content) {
    return mutate(`/sales-copilot/conversations/${conversationId}/notes`, {
      method: 'POST',
      body: JSON.stringify({ content }),
    });
  },

  async updateLeadStage(conversationId, stage, reason = '') {
    return mutate(`/sales-copilot/conversations/${conversationId}/lead-stage`, {
      method: 'PATCH',
      body: JSON.stringify({ stage, reason }),
    });
  },

  async updateTaskStatus(taskId, status) {
    return mutate(`/sales-copilot/tasks/${taskId}`, {
      method: 'PATCH',
      body: JSON.stringify({ status }),
    });
  },

  async seedDemoData() {
    return request('/sales-copilot/seed-demo-data', {
      method: 'POST',
    });
  },
};
