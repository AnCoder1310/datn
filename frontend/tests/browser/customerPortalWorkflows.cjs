const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const base = process.env.TEST_BASE_URL;
const api = (path) => `${base}/api/v1${path}`;
const unique = randomUUID().slice(0, 8);
const username = `portal-${unique}`;
const password = 'Portal test password 26!';
const root = '/sales-copilot/customer/me';

async function run() {
  const browser = await chromium.launch({ executablePath: process.env.PLAYWRIGHT_CHROMIUM });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
    const advisor = await browser.newContext();
    page.setDefaultTimeout(12000);
    const failures = [];
    const liveEvents = [];
    page.on('websocket', socket => {
      if (!socket.url().includes('/live/ws')) return;
      socket.on('framereceived', ({ payload }) => liveEvents.push(JSON.parse(String(payload))));
    });
    page.on('pageerror', error => failures.push(error.message));
    await page.goto(base);
    await page.getByRole('button', { name: 'Đăng ký tại đây' }).click();
    await page.getByLabel('Họ và tên').fill('Khách Portal');
    await page.getByLabel('Email hoặc tên đăng nhập').fill(username);
    await page.getByLabel('Mật khẩu', { exact: true }).fill(password);
    await page.getByRole('button', { name: 'Tạo tài khoản', exact: true }).click();
    await page.getByRole('heading', { name: 'Xin chào, Khách Portal' }).waitFor();
    const nav = page.getByRole('navigation', { name: 'Cổng khách hàng' });
    await nav.getByRole('button', { name: 'Hồ sơ cá nhân' }).click();
    await page.getByLabel('Họ và tên').fill('Mai Portal');
    await page.getByLabel('Email', { exact: true }).fill('mai@example.test');
    await page.getByLabel('Số điện thoại', { exact: true }).fill('0901234567');
    await page.getByRole('button', { name: 'Lưu thông tin' }).click();
    await page.getByText('Đã lưu thông tin cá nhân.').waitFor();
    const avatar = await page.evaluate(() => {
      const canvas = document.createElement('canvas');
      canvas.width = 32;
      canvas.height = 32;
      const ctx = canvas.getContext('2d');
      ctx.fillRect(0, 0, 32, 32);
      return canvas.toDataURL('image/png').split(',')[1];
    });
    await page.getByLabel('Ảnh đại diện').setInputFiles({ name: 'portal.png', mimeType: 'image/png', buffer: Buffer.from(avatar, 'base64') });
    await page.getByText('Đã cập nhật ảnh đại diện.').waitFor();
    await page.locator('.cp-header-profile img').waitFor();
    await nav.getByRole('button', { name: 'Khám phá xe' }).click();
    await page.getByRole('textbox', { name: 'Tìm dòng xe' }).fill('VF 5');
    const vehicle = page.locator('.cp-vehicle');
    assert.equal(await vehicle.count(), 1);
    await vehicle.getByRole('button', { name: 'Lưu VF 5' }).click();
    await vehicle.getByRole('button', { name: 'Bỏ lưu VF 5' }).waitFor();
    await nav.getByRole('button', { name: 'Xe quan tâm' }).click();
    await page.getByRole('heading', { name: 'VinFast VF 5 Plus' }).waitFor();
    const showroomListPath = '**/api/v1/sales-copilot/customer/me/showrooms?*';
    await page.route(showroomListPath, route => route.fulfill({ json: [] }));
    await page.getByRole('button', { name: 'Đặt lịch tư vấn', exact: true }).click();
    await page.getByRole('heading', { name: 'Chưa có showroom tiếp nhận' }).waitFor();
    assert.equal(await page.getByLabel('Showroom', { exact: true }).count(), 0);
    await page.unroute(showroomListPath);
    await page.getByRole('button', { name: 'Tải lại danh sách' }).click();
    assert.equal(await page.getByLabel(/Dòng xe/).inputValue(), 'VF 5');
    const showroom = page.getByLabel('Showroom', { exact: true });
    const recommended = page.getByRole('radio', { name: /Hệ thống đề xuất tư vấn viên/ });
    if (process.env.CUSTOMER_BROWSER_ALT_SHOWROOM) {
      await page.getByRole('textbox', { name: 'Tìm showroom' }).fill('chi nhanh');
      await showroom.selectOption({ label: process.env.CUSTOMER_BROWSER_ALT_SHOWROOM });
      const alternate = page.getByRole('radio', { name: /Tư vấn viên chi nhánh/ });
      await alternate.check();
      await page.getByText('Tư vấn viên đang offline. Phản hồi có thể chậm hơn.').waitFor();
      await page.getByRole('textbox', { name: 'Tìm showroom' }).fill('');
      await showroom.selectOption({ label: 'Showroom Portal QA' });
      await alternate.waitFor({ state: 'hidden' });
    }
    await showroom.selectOption({ label: 'Showroom Portal QA' });
    const specific = page.getByRole('radio', { name: /Tư vấn viên kiểm thử/ });
    await specific.waitFor();
    assert.ok(await recommended.isChecked());
    await specific.check();
    await page.getByRole('button', { name: 'Gửi yêu cầu' }).click();
    await page.getByRole('heading', { name: 'Đã gửi yêu cầu' }).waitFor();
    const customer = await (await page.request.get(api(`${root}/portal`))).json();
    const conversation = customer.conversations[0].id;
    assert.equal(customer.requests[0].kind, 'consultation');
    await page.getByRole('button', { name: 'Nhắn tư vấn viên' }).click();
    await page.getByRole('heading', { name: 'Tư vấn viên kiểm thử' }).waitFor();
    await page.getByRole('textbox', { name: 'Tin nhắn' }).fill('Tôi muốn lái thử VF 5.');
    await page.getByRole('button', { name: 'Gửi tin' }).click();
    const messageList = page.getByRole('list', { name: 'Tin nhắn' });
    await messageList.getByText('Tôi muốn lái thử VF 5.', { exact: true }).waitFor();

    const login = await advisor.request.post(api('/auth/login'), {
      data: { username: 'routing.advisor.test', password: 'assignment temporary test secret' },
    });
    assert.equal(login.status(), 200);
    const messages = await (await advisor.request.get(api(`/live/chat/${conversation}`))).json();
    const received = messages.messages.find((row) => row.content === 'Tôi muốn lái thử VF 5.');
    assert.ok(received);
    assert.equal((await advisor.request.post(api(`/live/chat/${conversation}/receipt`), { data: { seq: received.seq, read: true } })).status(), 204);
    await messageList.getByText('Đã xem', { exact: true }).last().waitFor();
    const sent = await advisor.request.post(api(`/live/chat/${conversation}`), {
      data: { content: 'Em đã nhận yêu cầu của anh/chị.', request_id: randomUUID() },
    });
    assert.equal(sent.status(), 201, await sent.text());
    await messageList.getByText('Em đã nhận yêu cầu của anh/chị.', { exact: true }).waitFor();
    assert.ok(liveEvents.some(frame => frame.event?.event_type === 'chat.message' && frame.event.entity_id === conversation));
    await page.getByRole('button', { name: /Thông báo, [1-9]/ }).click();
    const notifications = page.getByRole('dialog', { name: 'Thông báo hệ thống' });
    await notifications.getByText('Tin nhắn mới', { exact: true }).waitFor();
    await notifications.getByRole('button', { name: 'Đánh dấu đã đọc' }).click();
    await notifications.getByText('0 thông báo chưa đọc').waitFor();
    await notifications.getByRole('button', { name: 'Đóng' }).click();

    await nav.getByRole('button', { name: 'Lái thử', exact: true }).click();
    await page.getByLabel('Dòng xe').selectOption('VF 7');
    await showroom.selectOption({ label: 'Showroom Portal QA' });
    await page.getByLabel('Ngày mong muốn').fill(process.env.CUSTOMER_BROWSER_DAY);
    const available = page.getByRole('group', { name: 'Khung giờ khả dụng' });
    const staleSlot = available.getByRole('button', { name: '10:00', exact: true });
    await staleSlot.waitFor();
    const conflictDay = process.env.CUSTOMER_BROWSER_DAY;
    const overlapping = await advisor.request.post(api('/sales-copilot/tasks'), { data: {
      title: 'Tư vấn chiếm khung giờ đang hiển thị', item_type: 'appointment', location: 'Showroom Portal QA',
      starts_at: `${conflictDay}T10:00:00+07:00`, ends_at: `${conflictDay}T10:30:00+07:00`,
    } });
    assert.equal(overlapping.status(), 201, await overlapping.text());
    await staleSlot.click();
    await page.getByRole('alert').filter({ hasText: /Khung giờ vừa được giữ hoặc đặt/ }).waitFor();
    await page.getByRole('group', { name: 'Giờ thay thế' }).waitFor();
    await available.getByRole('button', { name: '09:00', exact: true }).click();
    await page.getByText(/Giữ đến/).waitFor();
    await page.getByRole('button', { name: 'Xác nhận đặt lịch' }).click();
    await page.getByRole('heading', { name: 'Lịch hẹn đã được xác nhận' }).waitFor();
    await page.getByRole('button', { name: 'Xem lịch hẹn' }).click();
    const appointment = page.locator('.cp-agenda-row').filter({ hasText: 'Lái thử VF 7' });
    await appointment.getByRole('button', { name: 'Chi tiết' }).click();
    await page.getByRole('button', { name: 'Đổi lịch', exact: true }).click();
    await showroom.selectOption({ label: 'Showroom Portal QA' });
    await page.getByLabel('Ngày mong muốn').fill(process.env.CUSTOMER_BROWSER_DAY);
    await available.getByRole('button', { name: '09:30', exact: true }).click();
    await page.getByRole('button', { name: 'Xác nhận đổi lịch' }).click();
    await page.getByRole('heading', { name: 'Đã đổi lịch hẹn' }).waitFor();
    await page.getByRole('button', { name: 'Xem lịch hẹn' }).click();
    await appointment.getByRole('button', { name: 'Chi tiết' }).click();
    await page.getByRole('button', { name: 'Hủy lịch', exact: true }).click();
    await page.getByRole('button', { name: 'Xác nhận hủy lịch' }).click();
    await page.getByText('Đã hủy lịch hẹn.', { exact: true }).waitFor();
    await page.getByRole('button', { name: 'Đã hủy', exact: true }).click();
    await appointment.getByText('Đã hủy', { exact: true }).waitFor();

    for (const width of [768, 390]) {
      await page.setViewportSize({ width, height: 844 });
      for (const tab of ['Tổng quan', 'Khám phá xe', 'Hội thoại', 'Lịch hẹn', 'Hồ sơ cá nhân']) {
        await nav.getByRole('button', { name: tab, exact: true }).click();
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `Overflow: ${tab} at ${width}`);
      }
    }
    const newPassword = 'Portal updated password 26!';
    await page.getByLabel('Mật khẩu hiện tại', { exact: true }).fill(password);
    await page.getByLabel('Mật khẩu mới', { exact: true }).fill(newPassword);
    await page.getByLabel('Xác nhận mật khẩu mới', { exact: true }).fill(newPassword);
    await page.getByRole('button', { name: 'Đổi mật khẩu', exact: true }).click();
    await page.getByRole('heading', { name: 'Đăng nhập' }).waitFor();
    await page.getByLabel('Email hoặc tên đăng nhập').fill(username);
    await page.getByLabel('Mật khẩu', { exact: true }).fill(newPassword);
    await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await page.getByRole('heading', { name: 'Xin chào, Mai Portal' }).waitFor();
    assert.deepEqual(failures, []);
    console.log('Customer portal passed real account creation, profile, vehicle search and favorites, realtime advisor chat and notifications, booking, rescheduling, cancellation and mobile overflow.');
  } catch (error) {
    const page = browser.contexts()[0]?.pages()[0];
    if (page && process.env.CUSTOMER_SCREENSHOT) await page.screenshot({ path: process.env.CUSTOMER_SCREENSHOT }).catch(() => {});
    throw error;
  } finally {
    await browser.close();
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
