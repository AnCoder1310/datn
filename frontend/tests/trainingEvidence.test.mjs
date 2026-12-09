import { test } from 'node:test';
import assert from 'node:assert/strict';
import { evidenceMessage } from '../src/shared/utils/trainingEvidence.js';

test('TR-01 links an exact quote to its message ID, including after messages are reordered', () => {
  const advisor = { message_id: 'advisor', content: 'Cho em hỏi anh chị chạy bao nhiêu km mỗi ngày?' };
  const customer = { message_id: 'customer', content: 'Anh chị chạy bao nhiêu km còn tùy ngày.' };
  assert.equal(evidenceMessage([customer, advisor], { message_id: 'advisor', quote: 'chạy bao nhiêu km' }), advisor);
  assert.equal(evidenceMessage([advisor, customer], { message_id: 'customer', quote: 'mỗi ngày' }), null);
  assert.equal(evidenceMessage([advisor], { message_id: 'missing', quote: 'chạy bao nhiêu km' }), null);
  assert.equal(evidenceMessage([advisor], { message_id: 'advisor', quote: ' ' }), null);
});
