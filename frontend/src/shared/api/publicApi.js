import { request } from './client.js';
import { notifyAgendaChange } from '../hooks/agendaResource.js';

async function mutate(endpoint, options) {
  const result = await request(endpoint, options);
  notifyAgendaChange();
  return result;
}

/** Anonymous endpoints (`/sales-copilot/public/*`), used by the customer site and the advisor test-drive desk. */
export const publicApi = {
  async submitPublicTestDrive(data) {
    return mutate('/sales-copilot/public/test-drive', {
      method: 'POST',
      body: JSON.stringify(data),
    });
  },
  async getPublicShowrooms() {
    return request('/sales-copilot/public/showrooms');
  },
};
