import assert from 'node:assert/strict';
import test from 'node:test';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { guardDecision, homeFor, ROLE_HOME } from '../src/shared/session/roleRoutes.js';
import { SessionContext } from '../src/shared/session/SessionProvider.jsx';
import AdminWorkspace from '../src/modules/admin/AdminWorkspace.jsx';
import ShowroomManagerWorkspace from '../src/modules/admin/showroom/ShowroomManagerWorkspace.jsx';
import AdvisorWorkspace from '../src/modules/advisor/AdvisorWorkspace.jsx';
import CustomerWorkspace from '../src/modules/customer/CustomerWorkspace.jsx';

const user = role => ({ user_id: `${role}-1`, username: `${role}.one`, display_name: role, role });

test('each role has exactly one home route', () => {
  assert.deepEqual(ROLE_HOME, { manager: '/admin', showroom_manager: '/admin/showroom', advisor: '/advisor', customer: '/customer' });
  assert.equal(homeFor('unknown'), '/');
});

test('guard renders a role area only for its roles and redirects everyone else home', () => {
  const areas = { '/admin': ['manager'], '/admin/showroom': ['showroom_manager'], '/advisor': ['advisor'], '/customer': ['customer'] };
  for (const [area, roles] of Object.entries(areas)) {
    for (const role of Object.keys(ROLE_HOME)) {
      const decision = guardDecision('authenticated', user(role), roles);
      if (roles.includes(role)) assert.deepEqual(decision, { allowed: true, redirect: null }, `${role} ${area}`);
      else assert.deepEqual(decision, { allowed: false, redirect: ROLE_HOME[role] }, `${role} ${area}`);
    }
  }
});

test('guard sends anonymous visitors to sign-in and waits while the session is checked', () => {
  assert.deepEqual(guardDecision('anonymous', null, ['advisor']), { allowed: false, redirect: '/' });
  assert.deepEqual(guardDecision('checking', null, ['advisor']), { allowed: false, redirect: null });
  assert.deepEqual(guardDecision('unavailable', null, ['advisor']), { allowed: false, redirect: null });
  assert.deepEqual(guardDecision('authenticated', { ...user('advisor'), must_change_password: true }, ['advisor']),
    { allowed: false, redirect: null });
});

function render(Component, role) {
  const notifications = { items: [], count: 3, more: false, error: '', unreadOnly: false, mark: async () => true };
  const session = {
    currentUser: user(role), role, authStatus: 'authenticated', notifications, isNotifOpen: false, setIsNotifOpen() {},
    logout: async () => {}, updateProfile: async () => {}, changePassword: async () => {},
  };
  return renderToStaticMarkup(React.createElement(SessionContext.Provider, { value: session }, React.createElement(Component)));
}

test('every role workspace renders inside the shared session', () => {
  assert.match(render(AdvisorWorkspace, 'advisor'), /app-container/);
  for (const [Component, role] of [[AdminWorkspace, 'manager'], [ShowroomManagerWorkspace, 'showroom_manager'], [CustomerWorkspace, 'customer']]) {
    assert.match(render(Component, role), /Đang tải không gian làm việc/, role);
  }
});
