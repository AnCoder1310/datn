# Database và migration

## Migration notification

- `src/integrations/notification_migration.py` thêm cột `dismissed_at` nullable vào bảng `copilot_notifications`. Dữ liệu cũ đọc như thông báo chưa bị ẩn. Giá trị đọc, payload, ID, thứ tự và khóa idempotency giữ nguyên.
- Migration kiểm tra sự tồn tại của cột và chạy trong giao dịch khởi tạo kho Sales hiện có dưới khóa schema. SQLite dùng `DATETIME`, PostgreSQL dùng `TIMESTAMP WITH TIME ZONE`. Cấu trúc DB mới khai báo cột trong metadata. Việc rollback binary cũ sẽ làm các thông báo đã ẩn hiện lại trên bản cũ; dữ liệu gốc vẫn đọc được. Duy trì schema mở rộng khi rollback ứng dụng.
- Kiểm tra fresh schema, dữ liệu thật trong SQLite tạm và migration schema cũ được liệt kê trong [kiểm thử](TEST_RESULTS.md). Chưa chạy migration trên PostgreSQL thật.

## Sử dụng schema đã có

- Advisor lifecycle cập nhật `users.active` cùng xóa session theo user và ghi audit. Không xóa người dùng, membership, dữ liệu CRM, lần luyện hoặc đánh giá.
- Ca và khoảng nghỉ dùng `sales_advisor_schedules` và `sales_advisor_leaves`. Đóng ca đổi cờ active. Hủy khoảng nghỉ tương lai xóa bản ghi lịch và giữ trước/sau trong audit.
- Booking dùng trigger phòng trùng appointment/hold hiện có cùng khóa application. Khóa thứ tự theo giao dịch cho booking, phân công và sửa ca. So sánh theo khoảng nửa mở để các ca liền kề hợp lệ.
- Phát hiện trùng showroom được áp dụng khi tạo hoặc đổi định danh showroom qua backend. Kiểm tra và ghi cùng khóa phân công. Chưa có unique constraint tương đương cho writer ngoài ứng dụng; giữ nguyên dữ liệu showroom có trước để tránh hợp nhất nhầm.
- Kiến trúc vẫn có DDL ở khởi tạo repo. Chưa có lịch sử migration chung, xác minh khóa/cạnh tranh PostgreSQL, kiểm kê bản ghi mồ côi hay diễn tập phục hồi trên bản sao production.

## Các bảng bổ sung theo metadata

- `sales_manager_showrooms` liên kết Manager với từng showroom và giữ khóa ngoại showroom. Các thao tác cấp hoặc thu hồi quyền dùng cùng khóa giao dịch phân công.
- `copilot_muted_notification_types` lưu tùy chọn theo người nhận và loại. Kiểu đã tắt vẫn giữ khóa chống gửi lặp trên bản ghi mới nhưng không phát sự kiện thông báo.
- `practice_training_plans` và `practice_training_plan_assignments` giữ mục tiêu, phiên đánh giá nguồn và các bài giao đã liên kết. Tiến độ lấy từ bài luyện thật.
