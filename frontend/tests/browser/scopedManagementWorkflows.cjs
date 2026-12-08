const assert = require('node:assert/strict');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');

const base = process.env.ASSIGNMENT_BROWSER_BASE_URL;
const api = `${base}/api/v1`;
const managerPassword = process.env.ASSIGNMENT_BROWSER_PASSWORD;
const initialPassword = 'Scoped QA start password 2026!';
const updatedPassword = 'Scoped QA changed password 2026!';

async function run() {
  const browser = await chromium.launch({ executablePath: process.env.PLAYWRIGHT_CHROMIUM });
  try {
    const manager = await browser.newPage();
    const login = (page, username, password) => page.request.post(`${api}/auth/login`, { data: { username, password } });
    assert.equal((await login(manager, process.env.ASSIGNMENT_BROWSER_USERNAME, managerPassword)).status(), 200);
    await manager.goto(base);
    await manager.getByRole('button', { name: 'Tài khoản', exact: true }).click();
    await manager.getByRole('button', { name: 'Tạo tài khoản quản lý showroom' }).click();
    const form = manager.getByRole('dialog', { name: 'Tạo tài khoản quản lý showroom' });
    await form.getByLabel('Họ tên').fill('Quản lý showroom QA');
    await form.getByLabel('Tên đăng nhập').fill('scoped.browser.qa');
    await form.getByLabel('Mật khẩu ban đầu').fill(initialPassword);
    await form.getByLabel('Showroom Portal QA').check();
    await form.getByRole('button', { name: 'Lưu', exact: true }).click();
    await manager.getByText('Đã tạo tài khoản quản lý showroom.').waitFor();

    const scoped = await browser.newPage({ viewport: { width: 390, height: 844 } });
    assert.equal((await login(scoped, 'scoped.browser.qa', initialPassword)).status(), 200);
    assert.equal((await scoped.request.post(`${api}/auth/change-password`, {
      data: { current_password: initialPassword, new_password: updatedPassword },
    })).status(), 204);
    assert.equal((await login(scoped, 'scoped.browser.qa', updatedPassword)).status(), 200);
    await scoped.goto(base);
    await scoped.getByRole('heading', { name: 'Showroom Portal QA', exact: true }).waitFor();
    await scoped.getByRole('table', { name: 'Khách hàng của showroom' }).waitFor();
    assert.equal((await scoped.request.get(`${api}/sales-copilot/manager/customers`)).status(), 403);
    assert.equal(await scoped.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true);

    const managerRow = manager.getByRole('row').filter({ hasText: 'scoped.browser.qa' });
    await managerRow.getByRole('button', { name: 'Sửa quyền showroom' }).click();
    const scopeEditor = manager.getByRole('dialog', { name: 'Sửa quyền showroom' });
    await scopeEditor.getByLabel('Showroom Portal QA').uncheck();
    await scopeEditor.getByRole('button', { name: 'Lưu', exact: true }).click();
    await manager.getByText('Đã cập nhật quyền showroom.').waitFor();
    await scoped.getByRole('button', { name: 'Tải lại showroom' }).click();
    await scoped.getByText('Bạn chưa được cấp quyền vào showroom đang hoạt động.').waitFor();

    await manager.getByRole('button', { name: 'Giao bài', exact: true }).click();
    await manager.getByRole('button', { name: 'Tạo kế hoạch', exact: true }).click();
    const plan = manager.getByRole('dialog', { name: 'Tạo kế hoạch luyện tập' });
    await plan.getByLabel('Tên kế hoạch').fill('Kế hoạch từ Chrome');
    await plan.getByLabel('Mục tiêu').fill('Luyện trả lời có nguồn');
    await plan.getByLabel('Tư vấn viên').selectOption({ label: 'Tư vấn viên đã sửa' });
    await plan.getByLabel('Bài giao từ giao diện').check();
    await plan.getByRole('button', { name: 'Lưu', exact: true }).click();
    await manager.getByText('Đã lưu kế hoạch.').waitFor();
    await manager.getByText(/Kế hoạch từ Chrome/).waitFor();

    await manager.getByRole('button', { name: /^Thông báo/ }).click();
    const drawer = manager.getByRole('dialog', { name: 'Thông báo hệ thống' });
    await drawer.getByRole('button', { name: 'Tùy chọn thông báo' }).click();
    const preference = drawer.getByLabel('Thông báo từ quản lý');
    const savedPreference = manager.waitForResponse(response =>
      response.request().method() === 'PUT' && response.url().endsWith('/notification-preferences/manager_notice'));
    await preference.click();
    assert.equal((await savedPreference).status(), 204);
    await preference.and(drawer.locator('input:not(:checked)')).waitFor();
    const settings = await manager.request.get(`${api}/sales-copilot/notification-preferences`);
    assert.ok((await settings.json()).muted.includes('manager_notice'));
    await drawer.getByRole('button', { name: 'Đóng', exact: true }).click();
    await manager.getByRole('button', { name: 'Kho tri thức', exact: true }).click();
    await manager.getByRole('table', { name: 'Tài liệu kho tri thức' }).getByRole('button', { name: 'Xem tài liệu' }).first().click();
    await manager.getByRole('dialog').getByText('Ngày hiệu lực', { exact: true }).waitFor();
    console.log('Chrome verified scoped account provisioning and revocation, plan creation, notification preferences and knowledge document inspection.');
  } finally {
    await browser.close();
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
