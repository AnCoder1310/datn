import { request } from './client';

export const authApi = {
  login(username, password, rememberMe) {
    return request('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password, remember_me: rememberMe }),
    });
  },

  registerCustomer(username, displayName, password) {
    return request('/auth/customers', {
      method: 'POST',
      body: JSON.stringify({ username, display_name: displayName, password }),
    });
  },

  getSession(options) {
    return request('/auth/session', options);
  },

  me() {
    return request('/auth/me');
  },

  updateProfile(displayName) {
    return request('/auth/profile', {
      method: 'PATCH',
      body: JSON.stringify({ display_name: displayName }),
    });
  },

  changePassword(currentPassword, newPassword) {
    return request('/auth/change-password', {
      method: 'POST',
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    });
  },

  logout() {
    return request('/auth/logout', { method: 'POST' });
  },
};
