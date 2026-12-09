import assert from 'node:assert/strict';
import test from 'node:test';
import { request, SESSION_REJECTED_EVENT } from '../src/shared/api/client.js';

for (const status of [401, 403]) {
  test(`a protected request returning ${status} keeps its original identity and is never replayed`, async (t) => {
    const response = t.mock.method(globalThis, 'fetch', async () => Response.json(
      { detail: 'Không có quyền thực hiện yêu cầu' }, { status },
    ));
    await assert.rejects(
      request('/sales-copilot/tasks', { method: 'POST', body: '{}' }),
      (error) => error.status === status,
    );
    assert.deepEqual(response.mock.calls.map(({ arguments: args }) => args[0]), ['/api/v1/sales-copilot/tasks']);
  });
}

test('protected 401 requests ask the app to recheck its session without replaying the request', async (t) => {
  const window = new EventTarget();
  globalThis.window = window;
  t.after(() => { delete globalThis.window; });
  const observed = t.mock.fn();
  window.addEventListener(SESSION_REJECTED_EVENT, observed);
  t.mock.method(globalThis, 'fetch', async () => Response.json({ detail: 'Chưa đăng nhập' }, { status: 401 }));

  await assert.rejects(request('/auth/login'));
  assert.equal(observed.mock.callCount(), 0);
  await assert.rejects(request('/sales-copilot/conversations'));
  assert.equal(observed.mock.callCount(), 1);
});
