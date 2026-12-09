import assert from 'node:assert/strict';
import test from 'node:test';
import { request } from '../src/shared/api/client.js';
import { postCopilotStream } from '../src/shared/api/copilotStream.js';
import { httpErrorMessage, NETWORK_MESSAGE, TIMEOUT_MESSAGE, userMessage } from '../src/shared/api/errors.js';

for (const browserText of ['Failed to fetch', 'Load failed', 'NetworkError when attempting to fetch resource.']) {
  test(`a dropped connection (${browserText}) reads as Vietnamese, the raw text stays for debugging`, async (t) => {
    t.mock.method(globalThis, 'fetch', async () => { throw new TypeError(browserText); });
    await assert.rejects(request('/live/manager-summary'), (error) => {
      assert.equal(error.message, NETWORK_MESSAGE);
      assert.equal(error.status, 0);
      assert.equal(error.code, 'network');
      assert.equal(error.detail, browserText);
      return true;
    });
  });
}

test('a timeout says so', async (t) => {
  t.mock.method(globalThis, 'fetch', (_url, { signal }) => new Promise((_resolve, reject) => {
    signal.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')));
  }));
  await assert.rejects(request('/slow', { timeout: 5 }), (error) => error.message === TIMEOUT_MESSAGE && error.code === 'timeout');
});

test('proxy error pages are replaced by a status message', async (t) => {
  t.mock.method(globalThis, 'fetch', async () => new Response('<html><h1>502 Bad Gateway</h1></html>', { status: 502 }));
  await assert.rejects(request('/sales-copilot/notifications'), (error) => {
    assert.equal(error.message, 'Máy chủ tạm thời không khả dụng. Vui lòng thử lại sau.');
    assert.equal(error.status, 502);
    return true;
  });
});

test('messages written by our API are kept', async (t) => {
  t.mock.method(globalThis, 'fetch', async () => Response.json({ detail: 'Khung giờ này đã có lịch hẹn.' }, { status: 409 }));
  await assert.rejects(request('/sales-copilot/customer/me/appointments', { method: 'POST', body: '{}' }),
    (error) => error.message === 'Khung giờ này đã có lịch hẹn.' && error.status === 409);
});

test('validation errors and unreadable responses get plain messages', async (t) => {
  t.mock.method(globalThis, 'fetch', async () => Response.json({ detail: [{ loc: ['body', 'name'], msg: 'Field required' }] }, { status: 422 }));
  await assert.rejects(request('/x', { method: 'POST' }), (error) => error.message === 'Dữ liệu gửi lên chưa hợp lệ. Vui lòng kiểm tra lại thông tin.');
  t.mock.restoreAll();
  t.mock.method(globalThis, 'fetch', async () => new Response('not json', { status: 200 }));
  await assert.rejects(request('/x'), (error) => error.code === 'invalid_response' && /không đọc được/.test(error.message));
});

test('every status has a message', () => {
  for (const status of [400, 401, 403, 404, 409, 413, 422, 429, 500, 502, 503, 504, 418, 599]) {
    const message = httpErrorMessage(status, null);
    assert.ok(message && !/[a-z]{4,} error/i.test(message), `${status}: ${message}`);
  }
  assert.equal(httpErrorMessage(500, 'Traceback (most recent call last): …'), 'Máy chủ gặp sự cố. Vui lòng thử lại sau.');
  assert.equal(userMessage(new TypeError('Failed to fetch')), NETWORK_MESSAGE);
});

test('Copilot streaming reports a dropped connection in Vietnamese', async (t) => {
  t.mock.method(globalThis, 'fetch', async () => { throw new TypeError('Failed to fetch'); });
  await assert.rejects(postCopilotStream('/api/v1/copilot/query/stream', { query: 'VF 8' }),
    (error) => error.message === NETWORK_MESSAGE && error.detail === 'Failed to fetch');
  t.mock.restoreAll();
  t.mock.method(globalThis, 'fetch', async () => Response.json({ detail: 'Dịch vụ tra cứu tạm thời không khả dụng. Vui lòng thử lại.' }, { status: 503 }));
  await assert.rejects(postCopilotStream('/api/v1/copilot/query/stream', { query: 'VF 8' }),
    (error) => error.message === 'Dịch vụ tra cứu tạm thời không khả dụng. Vui lòng thử lại.' && error.status === 503);
});
