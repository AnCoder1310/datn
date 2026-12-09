import { request } from './client.js';

/** Practice scenario catalog: readable by advisors (to practise) and managers (to assign and review). */
export const scenarioApi = {
  getScenarios({ signal } = {}) {
    return request('/practice/scenarios', { method: 'GET', signal, timeout: 15000 });
  },
};
