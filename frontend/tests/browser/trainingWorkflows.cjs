const assert = require('node:assert/strict');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const executablePath = process.env.PLAYWRIGHT_CHROMIUM || undefined;
const base = process.env.TEST_BASE_URL || 'http://127.0.0.1:3000/';
const scenario = { scenario_id: 's1', title: 'Luyện tư vấn VF 7', difficulty: 'Medium', training_objective: 'Tìm hiểu nhu cầu', visible_context: 'Khách hỏi về VF 7' };
const messages = [{ message_id: 'cust', role: 'customer', content: 'Anh muốn biết thêm về VF 7.' }, { message_id: 'msg', role: 'advisor', content: 'Cho em hỏi anh chạy bao nhiêu km mỗi ngày?', timestamp: '2026-11-25T10:00:00Z' }];
const summary = { scenario_id: 's1', advisor_id: 'advisor', session_id: 'a1', completed_at: '2026-11-25T10:10:00Z', started_at: '2026-11-25T10:00:00Z', ai_score: 1, evaluation_status: 'complete', review_status: 'pending_manager_review' };
const criterion = { criterion: 'need_discovery', status: 'assessed', score: 1, evidence: [{ message_id: 'msg', quote: 'chạy bao nhiêu km' }, { message_id: 'msg', quote: 'Trích dẫn không có thật' }], reason: 'Chưa hỏi thói quen sạc.', improvement_suggestion: 'Hỏi thói quen sạc trước khi tư vấn.' };
criterion.practice_example = 'Anh thường đỗ xe ở đâu sau giờ làm ạ?';
criterion.score_basis = 'Mức 1/3 vì chưa đạt «Khai thác nhu cầu ảnh hưởng quyết định».';
criterion.checks = [{
  check_id: 'decision_relevant_need',
  label: 'Khai thác nhu cầu ảnh hưởng quyết định',
  verdict: 'missed',
  evidence: [{ message_id: 'msg', quote: 'chạy bao nhiêu km mỗi ngày' }],
  reason: 'Đã hỏi quãng đường, cần hỏi thêm chỗ đỗ và khả năng sạc.',
}];
const grade = { session_id: 'a1', scenario_id: 's1', overall_score: 1, passed: false, rubric_version: '1', assessed_criteria_count: 1, evaluations: [criterion], summary_strengths: ['Câu hỏi rõ'], summary_weaknesses: ['Chưa hỏi về sạc'], review_status: 'pending_manager_review' };
const session = { session_id: 'a1', scenario_id: 's1', visible_context: 'Khách hỏi về VF 7', difficulty: 'Medium', conversation_stage: 'opening', turn_count: 1, max_turns: 10, termination_status: 'advisor_ended', messages };
const attempt = { attempt: summary, session, ai_evaluation: { session_id: 'a1', evaluation_status: 'complete', result: grade }, recommended_focus: { source_session_id: 'a1', criterion: { ...criterion, evidence: [criterion.evidence[0]] } } };
const quote = 'Tôi muốn đặt lịch lái thử VF 7 tại Sunrise.';
const proposal = { id: 'p1', operation: 'create', activity_kind: 'test_drive', action: 'Lái thử VF 7', vehicle: 'VF 7', starts_at: null, ends_at: null, location: 'Sunrise', status: 'pending', customer_request: { conversation_id: 'c1', message_id: 'cm1', quote } };
const customer = { conversation_id: 'c1', customer_id: 'customer', customer_name: 'Khách kiểm thử', last_message: quote, last_sender_role: 'customer' };
const legacyAppointment = { id: 'legacy-appointment', title: 'Hẹn lái thử VF 7', item_type: 'appointment', location: '', starts_at: '2026-11-10T15:00:00+07:00', ends_at: '2026-11-10T16:00:00+07:00', status: 'pending' };

async function setup(browser, role, width) {
  const page = await browser.newPage({ viewport: { width, height: 900 }, reducedMotion: 'reduce' });
  page.setDefaultTimeout(5000);
  const calls = { target: [], appointment: [], taskStatus: [], review: [], notes: [], transfer: [] };
  let leadOwner = 'advisor';
  const activities = [];
  let appointmentSaved = false;
  let legacyAppointmentStatus = legacyAppointment.status;
  let reviewSaved = false;
  await page.route('**/api/v1/**', (route) => {
    const method = route.request().method();
    const path = new URL(route.request().url()).pathname.replace('/api/v1', '');
    const fulfill = (json) => route.fulfill({ json });
    if (path === '/auth/session') return fulfill({ authenticated: true, user: { user_id: role, role, username: 'qa', display_name: 'QA' } });
    if (path === '/practice/scenarios') return fulfill([scenario]);
    if (path === '/practice/progress') return fulfill({ approved_sessions: 2, overall_avg: 2.4, criteria: {}, scenarios: {}, trend: [] });
    if (path === '/practice/history' || path === '/manager/attempts' || path === '/manager/reviews') return fulfill([summary]);
    if (path === '/manager/attempts/page') return fulfill({ items: [summary], total_items: 1, page: 1, page_size: 10 });
    if (path === '/practice/a1/attempt') return fulfill(attempt);
    if (path === '/practice/a1/targeted') {
      calls.target.push(route.request().postDataJSON());
      return fulfill({ ...session, session_id: 'drill', termination_status: 'active', turn_count: 0, messages: [], targeted_objective: criterion.improvement_suggestion });
    }
    if (path === '/manager/reviews/a1' && method === 'PATCH') {
      calls.review.push(route.request().postDataJSON());
      reviewSaved = true;
      return fulfill({ ok: true });
    }
    if (path === '/manager/reviews/a1') return fulfill(reviewSaved
      ? { ...attempt, manager_review: { approved_result: { ...grade, overall_score: 2 } } }
      : attempt);
    if (path === '/sales-copilot/manager/lead-attention') return fulfill({
      items: [{ customer_id: 'customer', name: 'Khách cần lái thử', location: 'Sunrise', advisor_id: leadOwner, overdue: 0, pending_test_drives: 1 }],
    });
    if (path === '/sales-copilot/manager/advisor-qualification') return fulfill([
      { advisor_id: 'advisor', display_name: 'Tư vấn cũ', qualified: true },
      { advisor_id: 'advisor-2', display_name: 'Tư vấn mới', qualified: true },
      { advisor_id: 'advisor-3', display_name: 'Chưa đạt chuẩn', qualified: false },
    ]);
    if (path === '/sales-copilot/manager/customers/customer/transfer-options') {
      return fulfill([{ id: 'advisor-2', name: 'Tư vấn mới' }]);
    }
    if (path === '/sales-copilot/customers/customer/transfer') {
      calls.transfer.push(route.request().postDataJSON());
      leadOwner = 'advisor-2';
      return fulfill({ status: 'success' });
    }
    if (path === '/sales-copilot/dashboard') return fulfill({ generated_at: '2026-11-25T08:00:00Z', today_appointments: [{id:'apt',title:'Lái thử chiều nay',item_type:'appointment',starts_at:'2026-11-25T13:00:00+07:00',ends_at:'2026-11-25T14:00:00+07:00'}], upcoming_appointments:[], customers:[customer], kpis:{}, portfolio_insights:{work_counts:{stale:19}}, work_items:{items:[],total:0} });
    if (path === '/sales-copilot/conversations') return fulfill([customer]);
    if (path === '/sales-copilot/conversations/c1/notes') {
      const { content } = route.request().postDataJSON();
      calls.notes.push(content);
      activities.push({ id: 'note', kind: 'note', text: content, occurred_at: '2026-11-25T09:00:00+07:00' });
      return route.fulfill({ status: 204 });
    }
    if (path === '/sales-copilot/tasks/legacy-appointment' && method === 'PATCH') {
      const changes = route.request().postDataJSON();
      calls.taskStatus.push(changes);
      legacyAppointmentStatus = changes.status;
      return fulfill({ status: 'success', task: { ...legacyAppointment, status: legacyAppointmentStatus } });
    }
    if (path === '/sales-copilot/conversations/c1') return fulfill({ ...customer, activities, tasks: [{ ...legacyAppointment, status: legacyAppointmentStatus }], message_total: 1, messages: [{ id: 'cm1', seq: 1, sent_at: '2026-11-25T08:00:00+07:00', sender_role: 'customer', content: quote }] });
    if (path === '/sales-copilot/customers/customer/intelligence') return fulfill({ proposals: appointmentSaved ? [] : [proposal] });
    if (path === '/sales-copilot/customers/customer/proposals/p1/review') {
      calls.appointment.push(route.request().postDataJSON());
      appointmentSaved = true;
      return fulfill([]);
    }
    if (path.endsWith('/diagnostic') || path.endsWith('/voice/usage')) return route.fulfill({ status: 404, json: {} });
    return fulfill([]);
  });
  page.on('pageerror', (failure) => console.error('Browser error', failure.message));
  await page.goto(base);
  await page.getByText('VinFast AI Sales', { exact: true }).first().waitFor().catch(() => {});

  return { page, calls };
}

(async () => {
  const browser = await chromium.launch({ executablePath, headless: true });
  try {
    const advisor = await setup(browser, 'advisor', 1440);
    const { page } = advisor;
    await page.getByRole('button', { name: 'Trợ lý Co-pilot', exact: true }).click();
    const banner = page.getByRole('region', { name: 'Dòng xe nổi bật' });
    const hub = page.getByRole('region', { name: 'Trung tâm điều hành kinh doanh' });
    const work = page.getByRole('heading', { name: 'Nhiệm vụ', exact: true });
    const top = (item) => item.evaluate((node) => node.getBoundingClientRect().top);
    await work.waitFor();
    assert.ok(await top(banner) < await top(hub));
    assert.ok(await top(hub) < await top(work));
    await banner.locator('.dashboard-product-image').waitFor();
    assert.ok(await banner.getByRole('button', { name: 'Lái thử', exact: true }).isVisible());
    const queue = page.locator('#agenda-primary-queue');
    assert.ok(await queue.evaluate((node) => node.getBoundingClientRect().left) < await work.evaluate((node) => node.getBoundingClientRect().left));
    await page.setViewportSize({ width: 390, height: 900 });
    assert.ok(await banner.evaluate((node) => node.getBoundingClientRect().right <= innerWidth));
    assert.ok(await banner.getByRole('button', { name: 'Xem bảng giá', exact: true }).isVisible());
    assert.ok(await top(queue) < await top(work));
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.locator('summary').filter({ hasText: 'Lịch hẹn hôm nay và tiến độ luyện tập' }).click();
    await page.getByText('Lái thử chiều nay').waitFor();
    await page.getByText('2 phiên đã duyệt', { exact: false }).waitFor();
    await page.getByRole('button', { name: 'Tiếp tục luyện tập' }).click();
    await page.locator('.ap-history-btn').first().click();
    await page.getByText('Chưa đạt yêu cầu', { exact: true }).waitFor();
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 900 });
      if (width === 390) await page.getByRole('button', { name: 'Nhận xét', exact: true }).click();
      await page.locator('.evaluation-observations').getByText('Khai thác nhu cầu ảnh hưởng quyết định').waitFor();
      await page.getByText(criterion.practice_example, { exact: false }).waitFor();
      await page.locator('.evaluation-score-basis').getByText(criterion.score_basis).waitFor();
      await page.locator('.evaluation-observations button').filter({ hasText: 'chạy bao nhiêu km mỗi ngày' }).click();
      await page.locator('.training-transcript mark').getByText('chạy bao nhiêu km mỗi ngày', { exact: true }).waitFor();
      assert.equal(await page.locator('.evaluation-quote button').filter({ hasText: 'Trích dẫn không có thật' }).count(), 0);
    }
    await page.getByRole('button', { name: 'Luyện lại kỹ năng này' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Nhắn tin' }).click();
    await page.locator('.pr-targeted-mobile').filter({ hasText: criterion.improvement_suggestion }).waitFor();
    assert.equal(advisor.calls.target.length, 1);
    console.log('TR-UI, TT-UI, DB-UI passed at 1440px and result at 390px.');

    const crm = await setup(browser, 'advisor', 1440);
    await crm.page.getByRole('button', { name: 'Trợ lý Co-pilot', exact: true }).click();
    await crm.page.getByRole('button', { name: 'Khách hàng', exact: true }).click();
    await crm.page.getByText('Khách kiểm thử', { exact: true }).first().click();
    const completeAppointment = crm.page.getByRole('button', { name: 'Đánh dấu hoàn thành: Hẹn lái thử VF 7' });
    await completeAppointment.click();
    await completeAppointment.waitFor({ state: 'hidden' });
    assert.deepEqual(crm.calls.taskStatus, [{ status: 'completed' }]);
    await crm.page.getByRole('button', { name: 'Tạo lịch hẹn', exact: true }).click();
    const booking = crm.page.getByRole('dialog', { name: 'Tạo lịch hẹn' });
    await booking.waitFor();
    const dates = booking.locator('input[type=datetime-local]');
    assert.equal(await dates.nth(0).inputValue(), '');
    assert.equal(await dates.nth(1).inputValue(), '');
    assert.ok(await booking.getByRole('button', { name: 'Xác nhận lịch hẹn' }).isDisabled());
    await dates.nth(0).fill('2026-12-01T15:00');
    await dates.nth(1).fill('2026-12-01T16:00');
    await booking.getByRole('button', { name: 'Xác nhận lịch hẹn' }).click();
    await crm.page.getByText('Đã lưu vào lịch.', { exact: true }).waitFor();
    assert.equal(crm.calls.appointment.length, 1);
    assert.equal(crm.calls.appointment[0].changes.location, 'Sunrise');
    const timeline = crm.page.getByRole('button', { name: /Lịch sử chăm sóc/ }).filter({ visible: true });
    if (await timeline.getAttribute('aria-expanded') === 'false') await timeline.click();
    await crm.page.getByLabel('Ghi chú nội bộ').fill('Khách rảnh vào buổi chiều');
    await crm.page.getByRole('button', { name: 'Lưu ghi chú' }).click();
    await crm.page.getByText('Ghi chú nội bộ · Khách rảnh vào buổi chiều').waitFor();
    assert.deepEqual(crm.calls.notes, ['Khách rảnh vào buổi chiều']);
    console.log('C360-UI passed: source-backed appointment and CRM note saved in the timeline.');

    const manager = await setup(browser, 'manager', 390);
    const salesQueue = manager.page.getByRole('region', { name: 'Khách hàng cần xử lý' });
    const transferOptions = '**/api/v1/sales-copilot/manager/customers/customer/transfer-options';
    const emptyOptions = route => route.fulfill({ json: [] });
    await manager.page.route(transferOptions, emptyOptions);
    await salesQueue.getByRole('button', { name: 'Bàn giao' }).click();
    const handover = manager.page.getByRole('dialog', { name: /Bàn giao khách hàng/ });
    await handover.getByText('Chưa có tư vấn viên khác đủ điều kiện tiếp nhận khách hàng này.').waitFor();
    assert.equal(await handover.getByRole('button', { name: 'Xác nhận bàn giao' }).count(), 0);
    await handover.getByRole('button', { name: 'Đóng', exact: true }).click();
    await manager.page.unroute(transferOptions, emptyOptions);
    await salesQueue.getByRole('button', { name: 'Bàn giao' }).click();
    const advisorSelect = handover.getByLabel('Tư vấn viên tiếp nhận');
    assert.equal(await advisorSelect.getByRole('option', { name: 'Chưa đạt chuẩn' }).count(), 0);
    await advisorSelect.selectOption('advisor-2');
    await handover.getByLabel('Lý do bàn giao').fill('Khách cần tư vấn chiều nay');
    await handover.getByRole('button', { name: 'Xác nhận bàn giao' }).click();
    await salesQueue.getByRole('cell', { name: 'Tư vấn mới' }).waitFor();
    assert.equal(manager.calls.transfer[0].expected_advisor_id, 'advisor');
    await manager.page.getByRole('button', { name: 'Mở menu quản lý' }).click();
    await manager.page.getByRole('dialog', { name: 'Menu quản lý' }).getByRole('button', { name: 'Lịch sử luyện tập' }).click();
    await manager.page.getByRole('button', { name: 'Xem bài của advisor' }).click();
    const review = manager.page.getByRole('dialog');
    await review.locator('.rp-quote').filter({ hasText: 'chạy bao nhiêu km' }).click();
    await review.locator('.rp-bubble mark').getByText('chạy bao nhiêu km', { exact: true }).waitFor();
    await review.getByRole('button', { name: 'Đánh giá', exact: true }).click();
    await review.getByRole('combobox', { name: 'Điểm duyệt' }).selectOption('2');
    await review.getByRole('button', { name: 'Duyệt bài này' }).click();
    await review.getByRole('alert').filter({ hasText: 'Nhập lý do sửa điểm' }).waitFor();
    await review.getByLabel(/Lý do sửa điểm/).fill('Đã hỏi quãng đường hàng ngày.');
    await review.getByRole('button', { name: 'Duyệt bài này' }).click();
    await review.waitFor({ state: 'hidden' });
    assert.equal(manager.calls.review.length, 1);
    assert.equal(manager.calls.review[0].score_overrides.need_discovery.score, 2);
    console.log('RV-UI passed at 390px: exact transcript highlight and reason-required approval.');
  } finally {
    await browser.close();
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
