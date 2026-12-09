import { request } from '../../../shared/api/client.js';
import { notifyAgendaChange } from '../../../shared/hooks/agendaResource.js';

async function mutate(endpoint, options) {
  const result = await request(endpoint, options);
  notifyAgendaChange();
  return result;
}

/** Signed-in Customer Portal endpoints (`/sales-copilot/customer/me/*`). IDs come from the session. */
export const customerPortalApi = {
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
};
