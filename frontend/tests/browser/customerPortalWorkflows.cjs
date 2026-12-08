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
    page.on('console', message => {
      if (message.type() === 'error' && /hydration|uncaught|chunkloaderror/i.test(message.text())) failures.push(message.text());
    });
    await page.goto(base);
    await page.getByRole('button', { name: 'Đăng ký tại đây' }).click();
    await page.getByLabel('Họ và tên').fill('Khách Portal');
    await page.getByLabel('Email hoặc tên đăng nhập').fill(username);
    await page.getByLabel('Mật khẩu', { exact: true }).fill(password);
    await page.getByRole('button', { name: 'Tạo tài khoản', exact: true }).click();
    const hero = page.getByRole('heading', { name: /future of mobility/i });
    const header = page.locator('.lx-header');
    const accountButton = header.getByRole('button', { name: 'Tài khoản', exact: true });
    const menuButton = header.getByRole('button', { name: 'Mở menu' });
    const catalogPages = new Set(['Khám phá xe', 'Danh mục và so sánh']);
    // Opens a page from the account dropdown on desktop or the full-screen menu on smaller screens.
    async function openAccountPage(name) {
      const viaMenu = await menuButton.isVisible();
      if (catalogPages.has(name)) {
        if (viaMenu) {
          await menuButton.click();
          await page.getByRole('dialog', { name: 'Menu điều hướng' }).getByRole('button', { name: /^Khám phá xe/ }).click();
        } else {
          await header.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('button', { name: 'Khám phá xe', exact: true }).click();
        }
        return;
      }
      if (viaMenu) {
        await menuButton.click();
        const menu = page.getByRole('dialog', { name: 'Menu điều hướng' });
        const label = name === 'Hội thoại' ? /^Tư vấn/ : new RegExp(`^${name}`);
        await menu.getByRole('button', { name: label }).first().click();
        return;
      }
      await accountButton.click();
      await page.locator('#lx-account').getByRole('button', { name: new RegExp(`^${name}`) }).click();
    }
    async function goHome() {
      await header.getByRole('link', { name: 'Trang chủ VinFast' }).click();
      await hero.waitFor();
    }
    await hero.waitFor();
    await header.evaluate((element) => { element.dataset.testSharedHeader = 'same'; });
    const mainNav = header.getByRole('navigation', { name: 'Điều hướng chính' });
    await mainNav.getByRole('button', { name: 'Tư vấn' }).click();
    await page.getByRole('heading', { name: 'Hội thoại', exact: true }).waitFor();
    assert.equal(await header.getAttribute('data-test-shared-header'), 'same');
    assert.equal(await mainNav.getByRole('button', { name: 'Tư vấn' }).getAttribute('aria-current'), 'page');
    assert.equal(await page.locator('.cp-nav').count(), 0);
    await mainNav.getByRole('button', { name: 'Showroom', exact: true }).click();
    await page.locator('#showroom').getByRole('heading', { name: 'Showroom Portal QA' }).waitFor();
    await goHome();
    const heroImage = page.getByRole('img', { name: 'VinFast VF 9', exact: true });
    await heroImage.waitFor();
    await page.waitForFunction(() => document.querySelector('.lx-hero-frame[data-active] img')?.naturalWidth > 0);
    const heroTiming = await heroImage.evaluate((img) => {
      const entry = performance.getEntriesByName(img.currentSrc).findLast((item) => item.entryType === 'resource');
      return entry && { durationMs: Math.round(entry.duration), kib: Math.round(entry.decodedBodySize / 1024) };
    });
    if (heroTiming) console.log('Local desktop hero image:', heroTiming);
    const spotlight = page.getByRole('region', { name: 'Xe điện nổi bật' });
    await spotlight.getByRole('button', { name: 'Ảnh tiếp theo' }).click();
    await spotlight.getByRole('heading', { name: /Chuẩn mực.*SUV điện/ }).waitFor();
    if (process.env.CUSTOMER_HOME_SCREENSHOTS) {
      await page.waitForFunction(() => document.querySelector('.lx-hero-frame[data-active] img')?.naturalWidth > 0);
      await page.screenshot({ path: `${process.env.CUSTOMER_HOME_SCREENSHOTS}/home-vf8.png` });
    }
    await spotlight.getByRole('button', { name: 'Tìm hiểu thêm' }).click();
    const detailHero = page.locator('.lx-detail-hero');
    await detailHero.getByRole('heading', { name: /^VF 8/ }).waitFor();
    await detailHero.getByRole('button', { name: 'Đặt lịch lái thử' }).click();
    assert.equal(await page.getByLabel('Dòng xe', { exact: true }).inputValue(), 'VF 8');
    await goHome();
    await mainNav.getByRole('button', { name: 'Dòng xe' }).click();
    await page.locator('#lx-models').getByRole('button', { name: /VF 9/ }).waitFor();
    if (process.env.CUSTOMER_HOME_SCREENSHOTS) {
      await page.screenshot({ path: `${process.env.CUSTOMER_HOME_SCREENSHOTS}/home-menu.png` });
    }
    await page.keyboard.press('Escape');
    await page.locator('#lx-models').waitFor({ state: 'hidden' });
    await header.getByRole('button', { name: 'Tìm mẫu xe' }).click();
    const searchDialog = page.getByRole('dialog', { name: 'Tìm mẫu xe' });
    await searchDialog.getByRole('searchbox').fill('vf6');
    assert.equal(await searchDialog.getByRole('listitem').count(), 1);
    await searchDialog.getByRole('button', { name: 'VF 6' }).click();
    await detailHero.getByRole('heading', { name: 'VF 6' }).waitFor();
    assert.equal((await page.request.get(api(`${root}/vehicles`))).status(), 200);
    await openAccountPage('Khám phá xe');
    const rows = page.locator('.lx-lineup-row');
    await page.getByRole('group', { name: 'Phân khúc' }).getByRole('button', { name: 'Xe cao cấp' }).click();
    await rows.getByRole('heading', { name: 'VF 9' }).waitFor();
    await page.getByRole('textbox', { name: 'Tìm dòng xe' }).fill('VF 9');
    assert.equal(await rows.count(), 1);
    await rows.getByRole('button', { name: 'Xem chi tiết', exact: true }).click();
    await page.locator('#thong-so').getByText('1.348.000.000', { exact: false }).first().waitFor();
    await goHome();
    await page.locator('#cong-nghe').getByRole('button', { name: 'Công nghệ pin' }).click();
    await page.locator('#cong-nghe').getByRole('link', { name: 'Tìm trạm sạc' }).waitFor();
    for (const width of [1920, 1440, 1280, 1024, 768, 390, 375, 360]) {
      await page.setViewportSize({ width, height: 900 });
      await page.evaluate(() => scrollTo(0, 0));
      const overflowing = await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth ? [] : [
        `Viewport ${innerWidth}, document ${document.documentElement.scrollWidth}`,
        ...[...document.querySelectorAll('.lx-home *')].filter((element) => {
          const rect = element.getBoundingClientRect();
          return rect.right > innerWidth + 1 && rect.width > 0 && !element.closest('.lx-hero-media, .lx-stage');
        }).slice(0, 8).map((element) => `${element.tagName}.${element.getAttribute('class')}:${Math.ceil(element.getBoundingClientRect().right)}`),
      ]);
      assert.deepEqual(overflowing, [], `Home overflow at ${width}`);
      if (process.env.CUSTOMER_HOME_SCREENSHOTS && [1440, 390].includes(width)) {
        await page.screenshot({ path: `${process.env.CUSTOMER_HOME_SCREENSHOTS}/home-${width}.png` });
      }
      if (await menuButton.isVisible()) {
        await menuButton.click();
        await page.getByRole('dialog', { name: 'Menu điều hướng' }).waitFor();
      } else {
        await accountButton.click();
        await page.locator('#lx-account').waitFor();
      }
      await page.keyboard.press('Escape');
    }
    await page.setViewportSize({ width: 1440, height: 900 });
    await openAccountPage('Hồ sơ cá nhân');
    await page.getByLabel('Họ và tên').fill('Mai Portal');
    await page.getByLabel('Email', { exact: true }).fill('mai@example.test');
    await page.getByLabel('Số điện thoại', { exact: true }).fill('0901234567');
    await page.getByLabel('Địa chỉ', { exact: true }).fill('Địa chỉ QA');
    await page.getByRole('button', { name: 'Lưu thông tin' }).click();
    await page.getByText('Đã lưu thông tin cá nhân.').waitFor();
    assert.equal((await (await page.request.get(api(`${root}/portal`))).json()).profile.address, 'Địa chỉ QA');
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
    await header.locator('.lx-account-btn .lx-avatar img').waitFor();
    await openAccountPage('Danh mục và so sánh');
    await page.getByRole('textbox', { name: 'Tìm dòng xe' }).fill('VF 5');
    const vehicle = page.locator('.lx-lineup-row');
    assert.equal(await vehicle.count(), 1);
    await vehicle.getByRole('button', { name: 'Lưu VF 5' }).click();
    await vehicle.getByRole('button', { name: 'Bỏ lưu VF 5' }).waitFor();
    await openAccountPage('Xe quan tâm');
    await page.getByRole('heading', { name: 'VF 5 Plus' }).waitFor();
    await openAccountPage('Danh mục và so sánh');
    await page.getByRole('checkbox', { name: 'So sánh VF 3', exact: true }).check();
    await page.getByRole('checkbox', { name: 'So sánh VF 5', exact: true }).check();
    await page.getByRole('button', { name: 'So sánh (2/3)' }).click();
    const comparison = page.locator('.lx-compare');
    await comparison.getByRole('region', { name: 'Bảng thông số so sánh' }).waitFor();
    if (process.env.CUSTOMER_HOME_SCREENSHOTS) {
      await page.screenshot({ path: `${process.env.CUSTOMER_HOME_SCREENSHOTS}/comparison-1440.png` });
    }
    await page.setViewportSize({ width: 390, height: 844 });
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.setViewportSize({ width: 1440, height: 900 });
    await comparison.getByRole('button', { name: 'Bỏ VF 3 khỏi so sánh' }).click();
    assert.equal(await comparison.locator('.lx-cmp-slot:not([data-empty])').count(), 1);
    await openAccountPage('Xe quan tâm');
    const showroomListPath = '**/api/v1/sales-copilot/customer/me/showrooms?*';
    await page.route(showroomListPath, route => route.fulfill({ json: [] }));
    await page.locator('.lx-lineup-row').getByRole('button', { name: 'Đặt lịch tư vấn', exact: true }).click();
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
    await page.getByRole('button', { name: 'Nhắn tư vấn viên', exact: true }).click();
    await page.getByRole('heading', { name: 'Tư vấn viên kiểm thử' }).waitFor();
    await page.getByRole('textbox', { name: 'Tin nhắn' }).fill('Tôi muốn lái thử VF 5.');
    await page.getByRole('button', { name: 'Gửi tin' }).click();
    const messageList = page.getByRole('list', { name: 'Tin nhắn' });
    await messageList.getByText('Tôi muốn lái thử VF 5.', { exact: true }).waitFor();
    await page.getByRole('textbox', { name: 'Tin nhắn' }).fill('Bản nháp cần giữ');
    await openAccountPage('Lịch hẹn');
    await page.getByRole('button', { name: 'Rút yêu cầu', exact: true }).click();
    await page.getByRole('button', { name: 'Xác nhận rút yêu cầu' }).click();
    await page.getByText('Đã rút yêu cầu.', { exact: true }).waitFor();
    await openAccountPage('Hội thoại');
    assert.equal(await page.getByRole('textbox', { name: 'Tin nhắn' }).inputValue(), 'Bản nháp cần giữ');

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

    await goHome();
    await openAccountPage('Đặt lịch tư vấn');
    await page.getByRole('group', { name: 'Loại lịch hẹn' }).getByRole('button', { name: 'Lái thử' }).click();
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

    for (const width of [1280, 1024, 768, 390, 375, 360]) {
      await page.setViewportSize({ width, height: 844 });
      for (const tab of ['Trang chủ', 'Danh mục và so sánh', 'Hội thoại', 'Lịch hẹn', 'Hồ sơ cá nhân']) {
        if (tab === 'Trang chủ') await goHome();
        else await openAccountPage(tab);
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
    await hero.waitFor();
    await page.route('**/_next/image?*', (route) => {
      const url = new URL(route.request().url());
      return url.searchParams.get('url') === '/vehicles/user/vf9-dark.jpg' ? route.abort('failed') : route.continue();
    });
    await page.reload();
    await hero.waitFor();
    await page.waitForFunction(() => {
      const image = document.querySelector('.lx-hero-frame[data-active] img');
      return image?.currentSrc.includes('vf9.jpg') && image.naturalWidth > 0;
    });
    if (await menuButton.isVisible()) {
      await menuButton.click();
      await page.getByRole('dialog', { name: 'Menu điều hướng' }).getByRole('button', { name: 'Đăng xuất' }).click();
    } else {
      await accountButton.click();
      await page.locator('#lx-account').getByRole('button', { name: 'Đăng xuất' }).click();
    }
    await page.getByRole('heading', { name: 'Đăng nhập' }).waitFor();
    assert.deepEqual(failures, []);
    console.log('Customer portal passed real account creation, profile, vehicle search, detail, comparison and favorites, realtime advisor chat and notifications, booking, rescheduling, cancellation and mobile overflow.');
  } catch (error) {
    const page = browser.contexts()[0]?.pages()[0];
    if (page && process.env.CUSTOMER_SCREENSHOT) await page.screenshot({ path: process.env.CUSTOMER_SCREENSHOT }).catch(() => {});
    throw error;
  } finally {
    await browser.close();
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
