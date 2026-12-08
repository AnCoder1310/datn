# Lỗi đã sửa và thay đổi API

## Tài khoản, lịch và showroom

- **Tài khoản Advisor thiếu vòng đời.** Thêm `GET /api/v1/auth/advisors` và `PATCH /api/v1/auth/advisors/{advisor_id}/status`. API danh sách trả định danh công khai với cờ active cho Manager. Thay đổi trạng thái lưu audit cùng giao dịch, kiểm tra phụ thuộc và thu hồi session. Endpoint tạo/đổi tên hiện hành giữ response thành công và có audit.
- **Ca làm chỉ có bảng dữ liệu.** Thêm `GET /api/v1/sales-copilot/manager/advisors/{advisor_id}/availability`. Các nhánh `POST /shifts`, `PUT /shifts/{id}`, `DELETE /shifts/{id}`, `POST /blocks` và `DELETE /blocks/{id}` áp dụng phạm vi Manager và kiểm tra xung đột.
- **Showroom có thể tạm dừng trong lúc còn lịch.** Route `PUT /api/v1/sales-copilot/manager/showrooms/{id}` trả 409 khi lịch hẹn hoặc giữ chỗ còn hiệu lực. Tạo/sửa trả 409 với tên và địa chỉ trùng sau chuẩn hóa. Tạo, cập nhật, phân công thành viên và xóa có audit.

## Thông báo, AI và frontend

- **Notification.** Thêm `PATCH /api/v1/sales-copilot/notifications/{id}/unread`, `DELETE /api/v1/sales-copilot/notifications/{id}` và `DELETE /api/v1/sales-copilot/notifications/read`. Lịch sử cá nhân được ẩn bằng timestamp, và lọc recipient tại truy vấn. Replay thông báo quản lý giữ ID cũ.
- **Draft tự bật khi reload.** Giao diện dùng giá trị server và vô hiệu hóa thao tác khi chưa lấy được tùy chọn. Đã bỏ việc ghi đè thành true ở bước nạp.
- **Đoạn trích sai tài liệu.** Route nguồn kiểm tra đồng thời document ID và chunk ID, trả 404 cho cặp sai.
- **Benchmark retrieval lỗi import.** Bỏ phụ thuộc router cũ, dùng adapter hiện tại, hỗ trợ ghi kết quả vào thư mục cô lập. Chuẩn hóa JSON định danh cấu hình capture.
- **Dialog và build.** Native dialog cho Modal chung, lazy-load các màn nặng. CI có job frontend chạy lint, Node tests và build. Lint của phạm vi backend trong CI đã sạch.

## Các mục sửa bổ sung

- **Quản lý showroom.** Admin tạo tài khoản và cập nhật phạm vi ở `/api/v1/auth/showroom-managers`. API `/api/v1/sales-copilot/showroom-manager` kiểm tra phạm vi khi đọc showroom và khi ghi liên hệ trong giao dịch.
- **Customer.** `PATCH /api/v1/sales-copilot/manager/customers/{id}/account-status` vô hiệu hóa hoặc khôi phục tài khoản đã liên kết. Hệ thống chặn thay đổi khi còn booking hoặc hold, đồng thời thu hồi phiên đang đăng nhập khi tắt tài khoản. Thao tác ghi thủ công phát hiện trùng số điện thoại chuẩn hóa trong cùng showroom.
- **Training Plan.** Admin tạo từ bài đã giao, sửa mục tiêu trước hoàn thành và lưu trữ sau hoàn thành. Advisor đọc được kế hoạch của mình từ `/api/v1/practice/training-plans`.
- **Thông báo và tài liệu.** Người dùng cập nhật loại thông báo tương lai qua `/api/v1/sales-copilot/notification-preferences`. Admin mở danh mục, trạng thái chỉ mục và chi tiết tài liệu qua `/api/v1/copilot/admin/knowledge`.
