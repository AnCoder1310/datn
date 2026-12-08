# Ma trận phân quyền đang thực thi

## Vai trò

- **Admin** — nhãn giao diện cho vai trò backend `manager`. Mã role lịch sử này tiếp tục đại diện cho quản trị toàn hệ thống, để các tài khoản quản trị đang dùng giữ quyền.
- **Manager** — role `showroom_manager` có quyền theo bảng `sales_manager_showrooms`. Admin cấp hoặc thu hồi từng showroom. Manager chỉ xem showroom đang hoạt động được cấp và đọc, tạo, sửa liên hệ khách hàng trong phạm vi. Các quyền lịch, đánh giá, handover và cấu hình toàn hệ thống thuộc Admin.
- **Advisor** — dùng CRM theo người phụ trách hiện hành, luyện tập và tra cứu theo tài khoản, xem hồ sơ và showroom của mình.
- **Customer** — dùng hồ sơ, xe quan tâm, lịch hẹn, hội thoại và thông báo của tài khoản đã xác thực. Các lựa chọn showroom/xe công khai chỉ phục vụ xem và gửi yêu cầu theo workflow.

## Quyền theo module, hành động và dữ liệu

- **Users / Advisors.** Admin lấy danh sách Advisor, tạo, đổi tên và V/K trong toàn bộ Advisor. Advisor và Customer cập nhật tên/mật khẩu của mình qua Auth. Advisor không thể đổi role, showroom hay active bằng self-service. Admin cấp Manager qua mục Tài khoản, với đổi mật khẩu bắt buộc ở lần đầu.
- **Showrooms / Shifts / Blocks.** Admin đọc, quản lý showroom, thành viên, ca và block. Advisor xem showroom của mình và lịch công việc riêng. Customer xem lựa chọn đủ điều kiện nhận lịch. Cập nhật cấu hình lịch bị từ chối cho Advisor và Customer.
- **Customers / Conversation / Booking.** Admin xem CRM, quản lý liên hệ, hàng chờ và handover ở toàn hệ thống. Admin có thể vô hiệu hóa và khôi phục Customer đã liên kết. Manager thao tác liên hệ trong showroom được cấp qua API riêng. Advisor dùng hồ sơ và booking đang được giao. Customer đọc, tạo, đổi hoặc hủy booking thuộc chính mình theo trạng thái và kiểm tra khung giờ. Có route công khai gửi yêu cầu với bề mặt phản hồi giới hạn.
- **Copilot / Knowledge.** Advisor tra cứu chung, đọc nguồn và session của mình, tra cứu theo hội thoại khi có quyền CRM. Manager và Customer bị chặn ở route Advisor. Kho chưa có ACL mức tài liệu cho dữ liệu nội bộ nên chưa phát hành Assistant công khai dựa trên corpus này.
- **Roleplay / Evaluation / Training.** Advisor tạo/đọc/tiếp tục/kết thúc phiên của mình và nhận bài giao. Admin đọc báo cáo, duyệt điểm qua workflow có lý do và quản lý Training Plan. Advisor chỉ xem kế hoạch của mình. Customer không có quyền. Điểm không có endpoint PATCH trực tiếp ngoài workflow duyệt.
- **Notifications.** Mọi vai trò xác thực xem, đọc, đánh dấu chưa đọc và ẩn thông báo của mình. Server truy vấn theo recipient, kể cả với ID do trình duyệt gửi. Người dùng cấu hình loại thông báo mình nhận từ thời điểm lưu. Admin có route gửi thông báo đến Advisor hoạt động.
- **Audit / Configuration.** Admin xem nhật ký hệ thống. Audit do backend ghi khi thao tác nghiệp vụ thành công. Secrets nằm ngoài UI. Chưa có quyền chỉnh sửa prompt/rubric/model qua API.

Các kiểm tra phạm vi đối tượng và phủ định quyền có ghi bằng chứng trong [kết quả kiểm thử](TEST_RESULTS.md).
