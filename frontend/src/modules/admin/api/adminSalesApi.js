import { request } from '../../../shared/api/client.js';

/** Manager-only Sales Copilot endpoints (`/sales-copilot/manager/*` and lead transfer). */
export const adminSalesApi = {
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
};
