const assert = require('node:assert/strict');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');

const base = process.env.ASSIGNMENT_BROWSER_BASE_URL;
const username = process.env.ASSIGNMENT_BROWSER_USERNAME;
const password = process.env.ASSIGNMENT_BROWSER_PASSWORD;

async function run() {
  const browser = await chromium.launch({ executablePath: process.env.PLAYWRIGHT_CHROMIUM });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    page.setDefaultTimeout(10000);
    await page.goto(base);
    await page.getByLabel('Email hoặc tên đăng nhập').fill(username);
    await page.getByLabel('Mật khẩu', { exact: true }).fill(password);
    await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await page.getByRole('button', { name: 'Tài khoản', exact: true }).click();
    const existing = page.getByRole('row').filter({ hasText: 'routing.advisor.test' });
    await existing.getByRole('button', { name: 'Lịch làm việc', exact: true }).click();
    const schedule = page.getByRole('region', { name: /Lịch làm việc của/ });
    await schedule.getByRole('button', { name: 'Thêm ca làm việc' }).click();
    const shiftForm = page.getByRole('dialog', { name: 'Ca làm việc hằng tuần' });
    await shiftForm.getByLabel('Showroom').selectOption({ label: 'Showroom Portal QA' });
    const sampleDay = new Date(process.env.CUSTOMER_BROWSER_DAY + 'T12:00:00Z');
    const weekday = String(sampleDay.getUTCDay() % 7);
    await shiftForm.getByLabel('Ngày trong tuần').selectOption(weekday);
    await shiftForm.getByLabel('Bắt đầu').fill('06:00');
    await shiftForm.getByLabel('Kết thúc').fill('07:00');
    await shiftForm.getByRole('button', { name: 'Lưu', exact: true }).click();
    const shiftRow = schedule.getByRole('row').filter({ hasText: '06:00 – 07:00' });
    await shiftRow.waitFor();
    await shiftRow.getByRole('button', { name: 'Sửa ca' }).click();
    await shiftForm.getByLabel('Kết thúc').fill('07:30');
    await shiftForm.getByRole('button', { name: 'Lưu', exact: true }).click();
    const edited = schedule.getByRole('row').filter({ hasText: '06:00 – 07:30' });
    await edited.getByRole('button', { name: 'Đóng ca' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Xác nhận' }).click();
    await edited.getByRole('button', { name: 'Mở lại' }).waitFor();
    for (const width of [1024, 768, 390]) {
      await page.setViewportSize({ width, height: 844 });
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), `Overflow at ${width}`);
    }
    await schedule.getByRole('button', { name: 'Đóng lịch' }).click();
    await page.setViewportSize({ width: 1440, height: 900 });

    const created = page.getByRole('row').filter({ hasText: 'admin.browser.created' });
    const accountTable = page.getByRole('table', { name: 'Danh sách tư vấn viên' });
    const selectPage = accountTable.getByRole('checkbox', { name: 'Chọn tất cả dòng trên trang' });
    await selectPage.check();
    assert.equal(await accountTable.locator('tbody input:checked').count(), await accountTable.locator('tbody tr').count());
    await selectPage.uncheck();
    await created.getByRole('checkbox').check();
    assert.equal(await selectPage.evaluate(input => input.indeterminate), true);
    await page.getByRole('button', { name: 'Vô hiệu hóa (1)', exact: true }).click();
    await page.getByRole('dialog', { name: 'Vô hiệu hóa', exact: true }).getByRole('button', { name: 'Hủy' }).click();
    await page.getByRole('button', { name: 'Bỏ chọn', exact: true }).click();
    await created.getByRole('button', { name: 'Vô hiệu hóa', exact: true }).click();
    await page.getByRole('dialog', { name: 'Vô hiệu hóa tài khoản' }).getByRole('button', { name: 'Vô hiệu hóa', exact: true }).click();
    await created.getByText('Đã vô hiệu hóa', { exact: true }).waitFor();
    await created.getByRole('button', { name: 'Khôi phục', exact: true }).click();
    await page.getByRole('dialog', { name: 'Khôi phục tài khoản' }).getByRole('button', { name: 'Khôi phục', exact: true }).click();
    await created.getByRole('button', { name: 'Vô hiệu hóa', exact: true }).waitFor();

    await page.getByRole('button', { name: /^Thông báo/ }).click();
    const notifications = page.getByRole('dialog', { name: 'Thông báo hệ thống' });
    const notice = notifications.getByText('Thông báo bàn giao QA', { exact: true });
    await notice.waitFor();
    await notifications.getByRole('button', { name: 'Đánh dấu đã đọc' }).click();
    await notifications.getByRole('button', { name: 'Đánh dấu chưa đọc: Thông báo bàn giao QA' }).click();
    await notifications.getByRole('button', { name: 'Xóa thông báo: Thông báo bàn giao QA' }).click();
    await notice.waitFor({ state: 'hidden' });
    console.log('Manager Chrome passed persisted schedule edit and closure, account disable/restore, notification unread/delete and responsive checks.');
  } finally {
    await browser.close();
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
