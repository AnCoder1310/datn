# Các vấn đề còn lại

## Điều kiện chặn nghiệm thu

1. **RBAC quản lý.** Admin có thể cấp và thu hồi showroom cho role `showroom_manager`. Phạm vi đã áp dụng cho showroom và tạo/đọc/sửa liên hệ CRM. Quản lý lịch, điều phối lead, báo cáo đào tạo và đánh giá theo showroom cần thêm quyền cụ thể và kiểm tra quan hệ trước khi mở cho Manager. Các tài khoản role `manager` lịch sử tiếp tục là Admin.
2. **Vòng đời và lịch sử dữ liệu.** Vòng đời Customer và kiểm tra trùng số điện thoại trong thao tác CRM thủ công đã có. Còn đối soát trùng lịch sử nhiều showroom, quản lý kỹ năng/hồ sơ Advisor đồng bộ, tránh ghi đè trạng thái từ màn cũ bằng optimistic concurrency trên toàn bộ form. Ca tuần lưu thời điểm audit thay đổi; chưa có lịch sử phiên bản theo ngày hiệu lực.
3. **Vehicle và Knowledge Base.** Admin đã xem được metadata, nội dung và trạng thái chỉ mục. Cần xác lập nguồn chính thức, ACL mức tài liệu, workflow nhập, duyệt, hết hiệu lực, lưu trữ và xuất bản index có rollback. Chưa bổ sung cơ sở dữ liệu xe hoặc nhập số liệu chưa có nguồn.
4. **Đào tạo và cấu hình.** Training Plan đã liên kết nhiều bài giao, theo dõi tiến độ từ đánh giá và lưu trữ khi hoàn thành. Còn đánh giá lại có phiên bản và màn so sánh, chính sách lưu trữ phiên và cấu hình model/prompt/rubric có audit. Cần xem lại liên kết lịch sử của kịch bản tùy chỉnh trước khi cho xóa/lưu trữ nhiều hơn.
5. **Assistant, Voice và chất lượng AI.** Cần kho công khai được phân loại và Assistant theo vai trò. Cần chạy provider thật, biết latency và fallback. Voice model, mic thật, ngữ âm và chi phí cần xác minh trong môi trường được cấp phép.
6. **Kiểm thử dịch vụ và vận hành.** Đã chạy tích hợp PostgreSQL, pgvector và Redis trên container QA, gồm tranh chấp khung giờ. Còn rollout nhiều replica, benchmark tải, backup/restore, migration trên bản sao staging, kiểm kê mồ côi và SCA cập nhật. Không kết luận không có lỗi nghiêm trọng còn lại từ phạm vi kiểm tra này.
7. **Quản lý secret bên ngoài repo.** Audit trước ghi nhận thông tin xác thực đã được chia sẻ qua chat. Quyền thu hồi thuộc nhà cung cấp hoặc chủ tài khoản. Lần này không dùng lại khóa hoặc thay đổi secrets bên ngoài. Trạng thái thu hồi và xử lý bản log lịch sử chưa được xác minh.
8. **Tương thích UI.** Cần thêm Safari/iOS, Android, trình đọc màn hình, tương tác touch và Web Vitals. Test Chrome theo luồng sử dụng không thay cho kiểm tra toàn bộ màn hình.
