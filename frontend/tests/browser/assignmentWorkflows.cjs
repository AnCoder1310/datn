const assert = require('node:assert/strict');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');

const base = process.env.ASSIGNMENT_BROWSER_BASE_URL;
const username = process.env.ASSIGNMENT_BROWSER_USERNAME;
const password = process.env.ASSIGNMENT_BROWSER_PASSWORD;
const advisor = 'Tư vấn viên kiểm thử';
if (!base || !username || !password) throw new Error('Set the isolated assignment browser test URL and credentials.');

async function run() {
  const browser = await chromium.launch({ executablePath: process.env.PLAYWRIGHT_CHROMIUM });
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const login = await page.request.post(`${base}/api/v1/auth/login`, { data: { username, password } });
    assert.ok(login.ok(), await login.text());
    await page.goto(base);
    await page.getByRole('button', { name: 'Showroom', exact: true }).click();
    await page.getByText('Chưa có showroom', { exact: true }).waitFor();
    await page.getByRole('button', { name: 'Thêm showroom', exact: true }).click();
    await page.getByLabel('Tên showroom', { exact: true }).fill('VinFast kiểm thử');
    await page.getByLabel('Địa chỉ', { exact: true }).fill('Địa chỉ kiểm thử');
    await page.getByRole('checkbox', { name: advisor, exact: true }).check();
    await page.getByRole('button', { name: 'Lưu showroom', exact: true }).click();
    await page.getByText('Đã lưu showroom.').waitFor();
    const showrooms = await (await page.request.get(`${base}/api/v1/sales-copilot/public/showrooms`)).json();
    const showroom = showrooms.find(row => row.name === 'VinFast kiểm thử');
    assert.ok(showroom);

    const intake = page.getByRole('table', { name: 'Tải tiếp nhận của tư vấn viên' })
      .getByRole('row').filter({ hasText: advisor });
    async function changeCapacity(capacity) {
      await intake.getByRole('button', { name: 'Chỉnh sửa', exact: true }).click();
      await page.getByLabel('Giới hạn điểm tải').fill(String(capacity));
      await page.getByRole('button', { name: 'Lưu', exact: true }).click();
      await page.getByText('Đã lưu cấu hình tiếp nhận.').waitFor();
    }
    await changeCapacity(4);
    for (const [index, name] of ['Khách được phân', 'Khách vào hàng chờ'].entries()) {
      const booking = await page.request.post(`${base}/api/v1/sales-copilot/public/test-drive`, { data: {
        name, phone: `090000000${index}`, showroom_id: showroom.id,
      } });
      assert.equal(booking.status(), 201, await booking.text());
    }
    await page.locator('.manager-page-heading').getByRole('button', { name: 'Làm mới', exact: true }).click();
    const queue = page.getByRole('table', { name: 'Khách chờ phân công' })
      .getByRole('row').filter({ hasText: 'Khách vào hàng chờ' });
    await queue.waitFor();
    assert.match(await intake.textContent(), /4 \/ 4/);
    await queue.getByRole('button', { name: 'Lịch sử phân công' }).click();
    const history = page.getByRole('dialog', { name: 'Lịch sử phân công · Khách vào hàng chờ' });
    await history.getByRole('listitem').getByText('Vào hàng chờ', { exact: true }).waitFor();
    assert.ok(await history.locator('time').first().getAttribute('datetime'));
    await page.keyboard.press('Escape');
    await changeCapacity(8);
    await queue.getByRole('combobox').selectOption({ label: advisor });
    await queue.getByRole('button', { name: 'Phân công', exact: true }).click();
    await page.getByText('Đã phân công khách hàng.').waitFor();
    await page.getByText('Hàng chờ đang trống.').waitFor();
    assert.match(await intake.textContent(), /8 \/ 8/);

    await changeCapacity(20);
    const directory = page.getByRole('region', { name: 'Danh sách khách hàng', exact: true }).filter({
      has: page.getByRole('heading', { name: 'Danh sách khách hàng', exact: true }),
    });
    await directory.getByRole('button', { name: 'Thêm khách hàng' }).click();
    const form = page.getByRole('dialog', { name: 'Thêm khách hàng' });
    await form.getByLabel('Họ và tên').fill('Đỗ Khách kiểm thử');
    await form.getByLabel('Điện thoại').fill('0900000020');
    await form.getByLabel('Showroom', { exact: true }).selectOption(showroom.id);
    await form.getByLabel('Tư vấn viên', { exact: true }).selectOption({ label: advisor });
    await form.getByRole('button', { name: 'Lưu khách hàng' }).click();
    await page.getByText('Đã thêm khách hàng.', { exact: true }).waitFor();
    const table = directory.getByRole('table');
    const customerRow = table.getByRole('row').filter({ hasText: 'Đỗ Khách kiểm thử' });
    await customerRow.getByText('VinFast kiểm thử', { exact: true }).waitFor();
    await customerRow.getByText(advisor, { exact: true }).waitFor();
    await customerRow.getByRole('button', { name: 'Sửa', exact: true }).click();
    const editor = page.getByRole('dialog', { name: 'Chỉnh sửa khách hàng' });
    await editor.getByLabel('Điện thoại').fill('0900000021');
    await editor.getByRole('button', { name: 'Lưu khách hàng' }).click();
    await customerRow.getByText('0900000021').waitFor();
    await customerRow.getByRole('button', { name: 'Bàn giao', exact: true }).click();
    const transfer = page.getByRole('dialog', { name: 'Bàn giao khách hàng', exact: true });
    await transfer.getByText('Chưa có tư vấn viên khác đủ điều kiện tiếp nhận khách hàng này.').waitFor();
    await transfer.getByRole('button', { name: 'Đóng', exact: true }).click();
    await directory.getByLabel('Tất cả showroom').selectOption(showroom.id);
    await directory.getByRole('searchbox').fill('do khach');
    await table.getByText('Đỗ Khách kiểm thử').waitFor();
    await directory.getByRole('searchbox').fill('khong-co-khach-nay');
    await directory.getByText('Không có kết quả phù hợp.').waitFor();

    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByRole('heading', { name: 'Tải tiếp nhận của tư vấn viên' }).scrollIntoViewIfNeeded();
    assert.equal(await page.getByRole('button', { name: 'Thêm showroom', exact: true }).count(), 1);
    assert.deepEqual(errors, []);
    console.log('Assignment browser flow passed at 1440px and rendered at 390px.');
  } finally {
    await browser.close();
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
