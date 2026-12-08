# Danh mục tài nguyên

OpenAPI xuất từ app QA có **148 đường dẫn và 172 thao tác HTTP** gồm 79 GET, 56 POST, 18 PATCH, 11 DELETE và 8 PUT. WebSocket realtime nằm ngoài OpenAPI.

## Danh tính và CRM

- **User / auth session / password change** — `users` giữ định danh và trạng thái. `auth_sessions` lưu hash token và hạn phiên. `password_change_required` kiểm soát mật khẩu khởi tạo. Python có các vai trò `manager`, `advisor`, `customer`.
- **Showroom / Advisor membership / intake / assignment** — `sales_showrooms`, `sales_advisor_showrooms`, `sales_assignment_settings`, `sales_assignment_queue`. Lịch sử phân công được ghi qua sự kiện CRM.
- **Hồ sơ khách hàng và contact** — `copilot_customers` là hồ sơ CRM. Tài khoản Customer và hồ sơ CRM là hai thực thể. Luồng cổng khách liên kết bằng định danh đăng nhập. `customer_portal_preferences` và bảng cổng khách liên quan giữ liên hệ, ảnh đại diện và xe lưu.
- **Conversation / Message / Lead knowledge** — hội thoại, message, snapshot, lead score, fact/proposal, ghi chú và timeline trong các bảng Copilot. Quyền theo chủ sở hữu hiện hành hoặc khách đã liên kết. Gợi ý AI và lịch sử phân tích có nguồn gắn với hội thoại.

## Hoạt động, đào tạo và tri thức

- **Task / Booking / Hold** — `copilot_followup_tasks`, `copilot_activity_details`, `sales_appointment_holds`. Booking đã xác nhận là appointment có khoảng thời gian. Yêu cầu tư vấn chưa có giờ chỉ là đầu việc.
- **Availability** — `sales_advisor_schedules` lưu ca tuần theo showroom. `sales_advisor_leaves` lưu khoảng không nhận lịch, dùng chung cho nghỉ, giải lao và chặn lịch.
- **Vehicle / Favorite** — xe đọc từ dữ liệu frontend và corpus. Favorite trong cổng khách được lưu theo tài khoản. Dữ liệu hiện thiếu catalog master có version, nguồn và trạng thái cho mọi dòng/phiên bản.
- **Knowledge** — `data/knowledge/corpus.json` và FAQ, chunk, Chroma hoặc pgvector, BM25 và index manifest. Đơn vị định danh gồm document ID, version và chunk ID. Chưa có tài nguyên upload quản trị từ UI.
- **Practice / Scenario** — scenario chuẩn và tùy chỉnh, checkpoint LangGraph, attempt và transcript; Voice có lưu mức sử dụng theo phiên.
- **Evaluation / Training** — draft chấm điểm, bản duyệt, rationale, targeted practice focus, assignment và liên kết assignment–attempt. Chưa có thực thể Training Plan nhiều mục tiêu độc lập.
- **Standalone Copilot session** — hội thoại riêng và lịch sử lookup. Hợp đồng tách session chung của Advisor và ngữ cảnh lookup gắn CRM.
- **Notification / Preferences** — `copilot_notifications`, tùy chọn AI của Advisor, bảng event và trạng thái presence. Thông báo thuộc người nhận, chứa timestamp đọc và ẩn.
- **Audit / Config** — `sales_audit_logs`, cấu hình môi trường và cấu hình rubric/prompt trong code. Secrets tiếp tục được đọc qua cấu hình môi trường. Không có API đọc/ghi secrets.

Chi tiết hành vi xem [ma trận CRUD](CRUD_MATRIX.md), [ma trận quyền](PERMISSION_MATRIX.md) và [thay đổi DB](DATABASE_CHANGES.md).
