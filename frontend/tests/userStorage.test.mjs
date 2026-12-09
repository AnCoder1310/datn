import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import {
  clearPersonalStorage, COPILOT_ACTIVE_SESSION_KEY, COPILOT_CHAT_PREFIX, PROFILE_DETAILS_PREFIX, SALES_WORKSPACE_PREFIX,
} from '../src/shared/session/userStorage.js';
import { readWorkspaceState } from '../src/modules/advisor/components/copilot/customerWorkspace/workspaceStorage.js';

function memoryStorage(entries = {}) {
  const map = new Map(Object.entries(entries));
  return {
    get length() { return map.size; },
    key: (index) => [...map.keys()][index] ?? null,
    getItem: (key) => (map.has(key) ? map.get(key) : null),
    setItem: (key, value) => map.set(key, String(value)),
    removeItem: (key) => map.delete(key),
    keys: () => [...map.keys()].sort(),
  };
}

test('ending a session removes chat history, drafts and profile notes but keeps UI preferences', () => {
  const local = memoryStorage({
    [`${COPILOT_CHAT_PREFIX}advisor.a`]: '[{"role":"user","content":"Khách Nguyễn Văn A, SĐT 0909…"}]',
    [COPILOT_ACTIVE_SESSION_KEY]: 'session-of-a',
    [`${SALES_WORKSPACE_PREFIX}user-a`]: '{"drafts":{"c1":"Chào anh A"}}',
    [`${PROFILE_DETAILS_PREFIX}user-a`]: '{"phone":"0909"}',
    'datatable:accounts': '{"hidden":["email"]}',
    'practice.mirror.captions': 'false',
  });
  const session = memoryStorage({ [`${COPILOT_CHAT_PREFIX}advisor.a`]: '[]', other: 'kept' });

  clearPersonalStorage([local, session]);

  assert.deepEqual(local.keys(), ['datatable:accounts', 'practice.mirror.captions']);
  assert.deepEqual(session.keys(), ['other']);
});

test('the next account sees nothing from the previous one', () => {
  const local = memoryStorage({ [`${SALES_WORKSPACE_PREFIX}user-a`]: '{"drafts":{"c1":"Chào anh A"}}' });
  clearPersonalStorage([local]);
  assert.deepEqual(readWorkspaceState(local, 'user-a'), { drafts: {}, starred: {} });
  assert.deepEqual(readWorkspaceState(local, 'user-b'), { drafts: {}, starred: {} });
});

test('disabled storage does not break logout', () => {
  const broken = { get length() { throw new Error('SecurityError'); } };
  assert.doesNotThrow(() => clearPersonalStorage([broken, undefined]));
});

test('every way a session ends goes through the clean-up', () => {
  const provider = readFileSync(new URL('../src/shared/session/SessionProvider.jsx', import.meta.url), 'utf8');
  const clearSession = provider.slice(provider.indexOf('const clearSession'), provider.indexOf('const checkSessionAgain'));
  assert.match(clearSession, /clearPersonalStorage\(\)/);
  // logout, password change and server-side rejection all call clearSession.
  assert.match(provider, /await authApi\.logout\(\);\s*clearSession\(\);/);
  assert.match(provider, /await authApi\.changePassword\([^)]*\);\s*clearSession\(\);/);
  const login = provider.slice(provider.indexOf('const login'), provider.indexOf('const registerCustomer'));
  assert.match(login, /clearPersonalStorage\(\)/);
  const practice = readFileSync(new URL('../src/modules/advisor/components/roleplay/PracticeRoom.jsx', import.meta.url), 'utf8');
  assert.match(practice, /authApi\.logout\(\); \} finally \{ clearPersonalStorage\(\);/);
});

test('components use the shared keys instead of their own copies', () => {
  for (const file of ['modules/advisor/components/copilot/CopilotView.jsx', 'modules/advisor/components/profile/ProfileView.jsx',
    'modules/advisor/components/copilot/customerWorkspace/workspaceStorage.js']) {
    const source = readFileSync(new URL(`../src/${file}`, import.meta.url), 'utf8');
    assert.doesNotMatch(source, /'copilot_active_session_id'|vinfast_copilot_chat_|sales-workspace:v1:|vinfast_profile_custom:/, file);
  }
});
