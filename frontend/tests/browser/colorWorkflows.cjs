const assert = require('node:assert/strict');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');

const navy = 'rgb(34, 63, 99)';
const base = process.env.ASSIGNMENT_BROWSER_BASE_URL;
async function checkColor(locator, property, expected) {
  await locator.waitFor();
  const element = await locator.elementHandle();
  try {
    await locator.page().waitForFunction(({ node, prop, value }) => getComputedStyle(node)[prop] === value,
      { node: element, prop: property, value: expected }, { timeout: 5000 });
  } catch {
    const actual = await locator.evaluate((node, prop) => ({ value: getComputedStyle(node)[prop], hover: node.matches(':hover'), active: node.matches(':active') }), property);
    assert.fail(`Expected ${property} ${expected}, got ${JSON.stringify(actual)}`);
  }
}

function luminance(color) {
  const channels = /^rgb\((\d+), (\d+), (\d+)\)$/.exec(color);
  assert.ok(channels, `Expected an opaque color, got ${color}`);
  const [red, green, blue] = channels.slice(1).map(value => {
    const channel = Number(value) / 255;
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
}

async function checkContrast(locator) {
  const { color, background, opacity } = await locator.evaluate(node => {
    const style = getComputedStyle(node);
    return { color: style.color, background: style.backgroundColor, opacity: style.opacity };
  });
  assert.equal(opacity, '1');
  const brightness = [luminance(color), luminance(background)];
  const ratio = (Math.max(...brightness) + 0.05) / (Math.min(...brightness) + 0.05);
  assert.ok(ratio >= 4.5, `${color} on ${background} has contrast ${ratio.toFixed(2)}`);
}

async function run() {
  const browser = await chromium.launch({ executablePath: process.env.PLAYWRIGHT_CHROMIUM });
  try {
    const manager = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    await manager.goto(base);
    const login = manager.getByRole('button', { name: 'Đăng nhập', exact: true });
    await login.waitFor();
    const heading = manager.getByRole('heading', { name: 'Đăng nhập', exact: true });
    const font = await heading.evaluate(async node => {
      const family = getComputedStyle(node).fontFamily;
      const loaded = await document.fonts.load('700 36px "Be Vietnam Pro"', 'Đăng nhập');
      return { family, loaded: loaded.every(face => face.status === 'loaded') && loaded.length > 0 };
    });
    if (process.env.LOGIN_QA_SCREENSHOTS) await manager.screenshot({ path: `${process.env.LOGIN_QA_SCREENSHOTS}/login-desktop.png` });
    assert.ok(font.family.includes('Be Vietnam Pro') && font.loaded, JSON.stringify(font));
    for (const width of [768, 390, 320]) {
      await manager.setViewportSize({ width, height: 844 });
      assert.ok(await manager.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      const photo = await manager.locator('.auth-entry-image').boundingBox();
      const form = await manager.locator('.auth-entry-panel').boundingBox();
      if (width >= 768) assert.ok(Math.abs(photo.width / width - .55) < .01 && form.x >= photo.width);
      else assert.ok(photo.height >= 160 && photo.height <= 200 && form.y >= photo.height);
      if (width === 390 && process.env.LOGIN_QA_SCREENSHOTS) await manager.screenshot({ path: `${process.env.LOGIN_QA_SCREENSHOTS}/login-mobile.png`, fullPage: true });
    }
    await manager.setViewportSize({ width: 1440, height: 900 });
    await manager.getByRole('button', { name: 'Bảo mật đăng nhập', exact: true }).click();
    await manager.getByRole('dialog', { name: 'Bảo mật đăng nhập' }).waitFor();
    await manager.keyboard.press('Escape');
    await manager.getByRole('dialog').waitFor({ state: 'hidden' });
    await checkColor(login, 'backgroundColor', 'rgb(43, 63, 99)');
    await login.hover();
    await checkColor(login, 'backgroundColor', 'rgb(29, 47, 75)');
    await checkContrast(login);
    await manager.mouse.down();
    await checkColor(login, 'backgroundColor', 'rgb(21, 36, 58)');
    await checkContrast(login);
    await manager.mouse.move(0, 0);
    await manager.mouse.up();
    await manager.getByRole('button', { name: 'Hiện mật khẩu' }).focus();
    await manager.keyboard.press('Tab');
    const remember = manager.getByRole('checkbox', { name: 'Ghi nhớ đăng nhập' });
    assert.equal(await remember.evaluate(node => node === document.activeElement), true);
    await manager.keyboard.press('Space');
    await manager.keyboard.press('Tab');
    assert.equal(await login.evaluate(node => node.matches(':focus-visible')), true);
    await checkColor(login, 'outlineStyle', 'solid');
    await manager.getByLabel('Email hoặc tên đăng nhập').fill(process.env.ASSIGNMENT_BROWSER_USERNAME);
    await manager.getByLabel('Mật khẩu', { exact: true }).fill(process.env.ASSIGNMENT_BROWSER_PASSWORD);
    const reveal = manager.getByRole('button', { name: 'Hiện mật khẩu' });
    await reveal.click();
    assert.equal(await manager.getByLabel('Mật khẩu', { exact: true }).getAttribute('type'), 'text');
    await manager.getByRole('button', { name: 'Ẩn mật khẩu' }).click();
    let finishLogin;
    const loginGate = new Promise(resolve => { finishLogin = resolve; });
    await manager.route('**/api/v1/auth/login', async route => {
      await loginGate;
      await route.continue();
    }, { times: 1 });
    try {
      await manager.getByLabel('Mật khẩu', { exact: true }).press('Enter');
      const busy = manager.getByRole('button', { name: 'Đang đăng nhập…', exact: true });
      await checkColor(busy, 'backgroundColor', 'rgb(229, 231, 235)');
      assert.equal(await busy.isDisabled(), true);
      await checkContrast(busy);
    } finally {
      finishLogin();
    }
    await checkColor(manager.locator('.admin-sidebar'), 'backgroundColor', navy);
    assert.ok((await manager.context().cookies()).some(cookie => cookie.httpOnly && cookie.expires > 0));
    await checkColor(manager.locator('.admin-header'), 'backgroundColor', 'rgb(255, 255, 255)');
    await manager.getByRole('button', { name: 'Kiểm toán', exact: true }).click();
    await checkColor(manager.getByRole('columnheader', { name: 'Thời gian' }), 'backgroundColor', 'rgb(243, 244, 246)');
    await manager.setViewportSize({ width: 390, height: 844 });
    await manager.getByRole('button', { name: 'Mở menu quản lý' }).click();
    await checkColor(manager.getByRole('dialog', { name: 'Menu quản lý' }), 'backgroundColor', navy);
    assert.ok(await manager.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));

    const advisor = await browser.newPage({ viewport: { width: 1280, height: 850 } });
    const response = await advisor.request.post(`${base}/api/v1/auth/login`, {
      data: { username: 'routing.advisor.test', password: 'assignment temporary test secret' },
    });
    assert.equal(response.status(), 200);
    const customer = { customer_id: 'stage-contrast', customer_name: 'Khách kiểm thử', stage: 'needs_confirmation' };
    await advisor.route('**/api/v1/sales-copilot/dashboard?*', route => route.fulfill({
      json: { customers: [customer], waiting_customers: [customer], stage_distribution: [{ stage: customer.stage, count: 1 }] },
    }));
    await advisor.goto(base);
    for (const tab of ['Trang chủ', 'Trợ lý Co-pilot', 'Phòng luyện tập', 'Kho kiến thức', 'Hồ sơ cá nhân']) {
      const button = advisor.getByRole('navigation', { name: 'Main Navigation' }).getByRole('button', { name: tab, exact: true });
      await button.click();
      await button.and(advisor.locator('[aria-current="page"]')).waitFor();
      await checkColor(button, 'color', navy);
      assert.ok(await advisor.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), tab);
      if (tab === 'Trợ lý Co-pilot') {
        const badge = advisor.locator('.agenda-stage-tag').filter({ hasText: /^Xác nhận$/ });
        await checkColor(badge, 'backgroundColor', 'rgb(232, 238, 245)');
        await checkContrast(badge);
        const consult = advisor.getByRole('button', { name: 'Tư vấn', exact: true });
        await checkContrast(consult);
        await consult.hover();
        await checkColor(consult, 'backgroundColor', 'rgb(27, 52, 82)');
        await checkContrast(consult);

        const featured = advisor.getByRole('region', { name: 'Dòng xe nổi bật' });
        await featured.getByRole('button', { name: /VinFast VF 5 Plus/ }).click();
        await featured.getByRole('button', { name: 'Lái thử', exact: true }).click();
        await advisor.getByText('CỔNG ĐĂNG KÝ LÁI THỬ TRỰC TUYẾN', { exact: true }).waitFor();
        await advisor.getByRole('button', { name: 'VF 5', pressed: true, exact: true }).waitFor();
        await advisor.getByRole('button', { name: 'Về hệ thống CRM nội bộ' }).click();
        await featured.getByRole('button', { name: 'Xem bảng giá', exact: true }).click();
        await advisor.getByRole('button', { name: /Giá & phí/, pressed: true }).waitFor();
        await advisor.getByRole('heading', { name: /Thông báo Chính sách Giá bán các Dòng xe VinFast/ }).waitFor();
      }
    }
    await advisor.getByRole('button', { name: 'Khách đặt lái thử' }).click();
    await advisor.locator('.vf-portal-shell').waitFor();
    console.log('Shared colors confirmed in Chrome across login, desktop/mobile management, advisor tabs and public booking.');
  } finally {
    await browser.close();
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
