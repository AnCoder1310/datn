const assert = require('node:assert/strict');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');

const base = process.env.ASSIGNMENT_BROWSER_BASE_URL;
const username = process.env.ASSIGNMENT_BROWSER_USERNAME;
const password = process.env.ASSIGNMENT_BROWSER_PASSWORD;
const advisor = 'Tư vấn viên kiểm thử';
if (!base || !username || !password) throw new Error('Set the isolated admin browser test URL and credentials.');

async function run() {
  const browser = await chromium.launch({ executablePath: process.env.PLAYWRIGHT_CHROMIUM });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    let loginCalls = 0;
    await page.route('**/api/v1/auth/login', async route => {
      loginCalls += 1;
      await new Promise(resolve => setTimeout(resolve, 320));
      await route.continue();
    });
    await page.goto(base);
    await page.getByRole('heading', { name: 'Đăng nhập', exact: true }).waitFor();
    assert.equal(await page.getByText('Dùng thử nhanh').count(), 0);
    const submit = page.getByRole('button', { name: 'Đăng nhập', exact: true });
    await submit.click();
    assert.equal(loginCalls, 0);
    await page.getByLabel('Email hoặc tên đăng nhập').fill(username);
    await page.getByLabel('Mật khẩu', { exact: true }).fill('incorrect password');
    await submit.click();
    await page.getByRole('alert').getByText('Tên đăng nhập hoặc mật khẩu chưa đúng.').waitFor();
    await page.getByLabel('Mật khẩu', { exact: true }).fill(password);
    await page.getByRole('button', { name: 'Hiện mật khẩu' }).click();
    assert.equal(await page.getByLabel('Mật khẩu', { exact: true }).getAttribute('type'), 'text');
    await page.getByRole('button', { name: 'Ẩn mật khẩu' }).click();
    await page.getByLabel('Mật khẩu', { exact: true }).press('Enter');
    await page.getByRole('button', { name: 'Đang đăng nhập…' }).waitFor();
    assert.ok(await page.getByRole('button', { name: 'Đang đăng nhập…' }).isDisabled());
    await page.locator('.auth-entry-form').dispatchEvent('submit');
    await page.getByRole('heading', { name: 'Tổng quan đội ngũ' }).waitFor();
    assert.equal(loginCalls, 2);

    const navigation = name => page.getByRole('button', { name, exact: true });
    await navigation('Thu gọn thanh điều hướng').click();
    assert.equal(await navigation('Kiểm toán').getAttribute('title'), 'Kiểm toán');
    await navigation('Mở rộng thanh điều hướng').click();
    await navigation('Tài khoản').click();
    const accountRow = page.getByRole('row').filter({ hasText: advisor });
    await accountRow.getByRole('button', { name: 'Sửa tên' }).click();
    await page.getByRole('dialog').getByLabel('Họ tên hiển thị').fill('Tư vấn viên đã sửa');
    await page.getByRole('dialog').getByRole('button', { name: 'Lưu tên' }).click();
    await page.getByRole('row').filter({ hasText: 'Tư vấn viên đã sửa' }).waitFor();

    await navigation('Tạo tài khoản tư vấn viên').click();
    await page.getByLabel('Họ tên tư vấn viên').fill('Tư vấn viên mới từ giao diện');
    await page.getByRole('textbox', { name: 'Tên đăng nhập', exact: true }).fill('admin.browser.created');
    await page.getByLabel('Mật khẩu khởi tạo').fill('ephemeral advisor password');
    await page.getByRole('button', { name: 'Tạo tài khoản Advisor' }).click();
    await page.getByRole('row').filter({ hasText: 'admin.browser.created' }).waitFor();

    await navigation('Giao bài').click();
    const assignmentForm = page.locator('.manager-assignment-form-card');
    await assignmentForm.getByLabel('Tiêu đề bài tập').fill('Bài giao từ giao diện');
    await assignmentForm.getByLabel('Tư vấn viên', { exact: true }).selectOption({ label: 'Tư vấn viên đã sửa' });
    await assignmentForm.getByLabel('Kịch bản', { exact: true }).selectOption({ index: 1 });
    await assignmentForm.getByRole('button', { name: 'Giao bài', exact: true }).click();
    await page.getByRole('table', { name: 'Bài đã giao' }).getByText('Bài giao từ giao diện', { exact: true }).waitFor();

    await navigation('Kiểm toán').click();
    const audit = page.getByRole('table', { name: 'Nhật ký kiểm toán' });
    await audit.waitFor();
    await page.getByText('Trang 1 / 3', { exact: true }).waitFor();
    await page.getByRole('button', { name: 'Trang sau' }).click();
    await page.getByText('Trang 2 / 3', { exact: true }).waitFor();
    await page.getByLabel('Số dòng').selectOption('25');
    await page.getByText('Trang 1 / 2', { exact: true }).waitFor();
    const scroller = page.getByRole('region', { name: 'Nhật ký kiểm toán' });
    const geometry = await scroller.evaluate(element => ({
      client: element.clientHeight, scroll: element.scrollHeight,
      sticky: getComputedStyle(element.querySelector('th')).position,
    }));
    assert.ok(geometry.scroll > geometry.client);
    assert.equal(geometry.sticky, 'sticky');
    await page.getByText('Cột hiển thị', { exact: true }).click();
    assert.ok(await page.getByRole('checkbox', { name: 'Hành động', exact: true }).isDisabled());
    await page.getByRole('checkbox', { name: 'Chi tiết', exact: true }).uncheck();
    assert.equal(await audit.getByRole('columnheader', { name: 'Chi tiết' }).count(), 0);
    await page.reload();
    await navigation('Kiểm toán').click();
    await audit.waitFor();
    assert.equal(await audit.getByRole('columnheader', { name: 'Chi tiết' }).count(), 0);
    await page.getByText('Cột hiển thị', { exact: true }).click();
    await page.getByRole('button', { name: 'Khôi phục mặc định' }).click();
    await audit.getByRole('columnheader', { name: 'Chi tiết' }).waitFor();
    await page.getByText('Cột hiển thị', { exact: true }).click();
    await page.getByLabel('Tất cả hành động').selectOption('REVIEW_APPROVED');
    await page.getByRole('searchbox').fill('audit-check-11');
    await audit.getByText('audit-check-11', { exact: true }).waitFor();
    await page.getByText('Trang 1 / 1', { exact: true }).waitFor();
    await audit.getByRole('button', { name: 'Thời gian' }).click();
    await page.locator('th[aria-sort="ascending"]').waitFor();
    await page.getByRole('searchbox').fill('no-such-audit-row');
    await page.getByText('Không có kết quả phù hợp.').waitFor();
    await page.getByRole('button', { name: 'Xóa bộ lọc' }).click();
    await audit.waitFor();

    await page.route('**/api/v1/manager/audit-logs?*', route => route.fulfill({
      status: 503, json: { detail: 'Không thể tải nhật ký kiểm toán.' },
    }), { times: 1 });
    await page.getByRole('button', { name: 'Làm mới', exact: true }).click();
    await page.getByRole('alert').getByText('Không thể tải nhật ký kiểm toán.').waitFor();
    await page.getByRole('button', { name: 'Thử lại', exact: true }).click();
    await audit.waitFor();

    for (const width of [1024, 768]) {
      await page.setViewportSize({ width, height: 844 });
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
    }
    await page.setViewportSize({ width: 390, height: 844 });
    const horizontal = await scroller.evaluate(element => ({
      own: element.scrollWidth > element.clientWidth,
      page: document.documentElement.scrollWidth <= window.innerWidth + 1,
    }));
    assert.deepEqual(horizontal, { own: true, page: true });
    await navigation('Mở menu quản lý').click();
    await page.getByRole('dialog', { name: 'Menu quản lý' }).getByRole('button', { name: 'Showroom', exact: true }).click();
    await page.getByRole('heading', { name: 'Showroom & khu vực' }).waitFor();
    await page.setViewportSize({ width: 1280, height: 900 });
    await navigation('Thêm showroom').click();
    await page.getByLabel('Tên showroom', { exact: true }).fill('Showroom vòng đời QA');
    await page.getByLabel('Địa chỉ', { exact: true }).fill('Địa chỉ kiểm thử');
    await page.getByRole('checkbox', { name: 'Tư vấn viên đã sửa', exact: true }).check();
    await navigation('Lưu showroom').click();
    const showroomRow = page.getByRole('row').filter({ hasText: 'Showroom vòng đời QA' });
    await showroomRow.getByRole('button', { name: 'Chi tiết' }).click();
    const roomDetail = page.getByRole('region', { name: 'Chi tiết showroom' });
    await roomDetail.getByRole('table', { name: 'Nhân sự showroom' }).getByText('Tư vấn viên đã sửa').waitFor();
    await page.setViewportSize({ width: 390, height: 844 });
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    await page.setViewportSize({ width: 1280, height: 900 });

    const advisorPage = await browser.newPage();
    assert.equal((await advisorPage.request.post(`${base}/api/v1/auth/login`, { data: {
      username: 'routing.advisor.test', password: 'assignment temporary test secret',
    } })).status(), 200);
    await advisorPage.goto(base);
    await advisorPage.getByRole('navigation', { name: 'Main Navigation' }).getByRole('button', { name: 'Hồ sơ cá nhân' }).click();
    const workplace = advisorPage.locator('.vf-account-details').filter({ hasText: 'Showroom được phân công' });
    await workplace.getByText(/Showroom vòng đời QA/).waitFor();
    await advisorPage.getByRole('button', { name: 'Chỉnh sửa hồ sơ' }).click();
    assert.equal(await advisorPage.getByRole('dialog').locator('#pf-showroom').count(), 0);
    await advisorPage.keyboard.press('Escape');

    await roomDetail.getByRole('button', { name: 'Sửa thông tin và nhân sự' }).click();
    await page.locator('.showroom-editor').getByLabel('Trạng thái', { exact: true }).selectOption('inactive');
    await navigation('Lưu showroom').click();
    await workplace.getByText(/Showroom vòng đời QA \(tạm dừng\)/).waitFor();
    await roomDetail.getByRole('button', { name: 'Xóa showroom' }).click();
    await page.getByRole('dialog', { name: 'Xóa showroom' }).getByRole('button', { name: 'Xác nhận xóa' }).click();
    await page.getByRole('alert').getByText('Hãy gỡ tư vấn viên khỏi showroom trước khi xóa.').waitFor();
    await roomDetail.getByRole('button', { name: 'Sửa thông tin và nhân sự' }).click();
    await page.getByRole('checkbox', { name: 'Tư vấn viên đã sửa', exact: true }).uncheck();
    await navigation('Lưu showroom').click();
    await roomDetail.getByText('Chưa gắn tư vấn viên.').waitFor();
    await roomDetail.getByRole('button', { name: 'Xóa showroom' }).click();
    await page.getByRole('dialog', { name: 'Xóa showroom' }).getByRole('button', { name: 'Xác nhận xóa' }).click();
    await page.getByText('Đã xóa showroom.', { exact: true }).waitFor();
    await showroomRow.waitFor({ state: 'hidden' });
    await page.getByRole('button', { name: /^Tài khoản Quản lý/ }).click();
    await page.getByRole('button', { name: 'Đăng xuất', exact: true }).click();
    await page.getByRole('heading', { name: 'Đăng nhập', exact: true }).waitFor();
    assert.deepEqual(errors, []);
    console.log('Admin browser passed: accounts, audit, showroom lifecycle, protected deletion and advisor profile updates.');
  } finally {
    await browser.close();
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
