# Nghiệp vụ và trạng thái

## Hai sai lệch đã xác nhận

**QA-01 · P1 · Bắt đầu bài được giao lặp tạo hai phiên.** Tạo bài cho tư vấn viên hợp lệ, sau đó gọi POST /practice/sessions hai lần liên tiếp cùng assignment_id và scenario_id trước khi hoàn thành. Hai request đều trả 201 và bảng practice_assignment_sessions có hai session_id khác nhau. Bài thử gọi router và dịch vụ thật với SQLite mới, máy mô phỏng persona và danh tính lấy từ fixture. Kỳ vọng start lặp trả phiên còn mở hoặc 409 để tránh hai nhánh đánh giá cùng thuộc một bài. Repository hiện chặn khi đã có COMPLETE và khóa chính là session_id. Đề xuất khóa bản ghi assignment và giữ một phiên đang hoạt động, cho phép retry theo hợp đồng. [Repository](../../src/integrations/practice_records.py) · [Truy vết TEST 13](07-e2e-regression-report.md)

**QA-02 · P1 nếu yêu cầu duyệt là bắt buộc · Chính sách đăng ký chưa thống nhất.** Chrome xác nhận khách tự đăng ký và đăng nhập để sử dụng cổng ngay. AuthService tạo customer ở trạng thái sử dụng mặc định. Kịch bản TEST 01 của yêu cầu kiểm định đòi đăng ký và được duyệt, nhưng không có bước Pending/duyệt/từ chối trong flow đăng ký hiện tại. Xác nhận chính sách với chủ nghiệp vụ. Nếu duyệt là điều kiện nghiệm thu, cần enforce từ đăng nhập và phiên server, thêm lý do từ chối và kiểm mọi đường portal. [Auth router](../../src/api/auth.py) · [Auth service](../../src/services/auth.py)

## Ma trận trạng thái và đối chứng

| Thực thể | Chuyển trạng thái và actor | Kết quả audit |
|---|---|---|
| Phiên xác thực | Không phiên → xác thực → hết hạn/thu hồi. Quản lý có thể đổi trạng thái tài khoản hợp lệ. | Auth/role, đổi mật khẩu và đăng xuất có testcase. /auth/session đọc phiên cho UI, không thấy API refresh token riêng. Phiên hết hạn và API role được kiểm qua suite; session dính reverse proxy production BLOCKED. |
| Bài giao | assigned → in_progress → completed theo attempt. Dịch vụ kiểm tư vấn viên hoạt động, kịch bản và hạn. | Luồng đúng và từ chối sai advisor/kịch bản VERIFIED. Hai lần start trước hoàn thành FAILED, QA-01. |
| Phiên luyện | Mở → ghi lượt tư vấn → phản hồi khách hoặc chờ thử lại → kết thúc → pending/failed/complete. | Có retry lưu lượt và kiểm ownership. Không đưa draft failed vào hàng duyệt. Đã chạy test repo và Chrome theo fixture. |
| Đánh giá | Bản nháp đủ điều kiện → quản lý kiểm bằng chứng → duyệt. Điểm đã đổi có lý do và điểm tổng tính lại. | VERIFIED. Điểm gốc, bằng chứng và review gắn session_id. Luyện lại chỉ từ phiên thuộc tư vấn viên và đủ điều kiện, có idempotency riêng. |
| Điều kiện nhận khách | NOT_QUALIFIED/PENDING_EVALUATION → QUALIFIED từ điểm đã duyệt; kiểm từng mục, điểm tổng ≥90 và vi phạm nghiêm trọng. | VERIFIED unit/service và booking. Hiện các ngưỡng trên thang 1–3 dẫn tới yêu cầu cả năm mục có điểm 3 với cấu hình mặc định. [Qualification](../../src/services/advisor_qualification.py) |
| Booking | Có giờ → hold hoặc gửi yêu cầu → confirmed/requested → đổi giờ hoặc hủy. Hold hết hạn hoặc được giải phóng. | VERIFIED ca làm, nghỉ, chồng lấn khác loại, giờ liền kề, giữ giờ, đổi thất bại giữ slot cũ, hủy mở slot và tranh slot trên cả SQLite và PostgreSQL. Redis live không tham gia quyết định giữ chỗ. |
| Phân công CRM | Chọn showroom → ứng viên đủ chuẩn/ca/tải → phân công hoặc chờ → bàn giao khi hợp lệ. | VERIFIED Chrome ở cả có chỗ và đầy tải, tạo khách có tư vấn viên, tìm kiếm danh sách. |
| Phát hành kho | draft → approved/rejected → published, hoặc trả về draft. | Duyệt dựa revision, tài liệu trùng ngày bị chặn, chỉ mục mới kiểm trước khi chuyển head. VERIFIED cho nhập/duyệt/phát hành, rollback khi embed lỗi và cập nhật giá. Quy trình thu hồi một bản phát hành sai chưa có UI thao tác. |
