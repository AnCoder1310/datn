# Luồng nghiệp vụ

## Lịch hẹn và phân công

1. Customer chọn showroom và loại yêu cầu. Backend lọc Advisor đang hoạt động, đã hoàn tất đổi mật khẩu, đạt chuẩn đánh giá, có liên kết showroom và còn khả năng tiếp nhận.
2. Khách đã có người phụ trách được ưu tiên giữ người hiện tại trong phạm vi hợp lệ. Với lựa chọn tự động, hệ thống so tỷ lệ tải có trọng số trên sức chứa, thời điểm nhận lead và ID cố định khi hòa.
3. Lấy khung giờ từ ca tuần, khoảng nghỉ, lịch hẹn và giữ chỗ. Dữ liệu trả về chỉ có tính thời điểm. Giữ chỗ có hạn và được ràng buộc với Customer, Advisor, showroom và giờ.
4. Xác nhận hoặc đổi lịch kiểm tra lại ownership, thời gian, loại lịch, trạng thái và candidate dưới khóa. Ghi lịch, assignment, lịch sử và outbox theo luồng của backend. Hủy giữ lại bản ghi. Xung đột trả 409 và có thể kèm giờ thay thế.
5. Việc đóng ca, thêm block, dừng showroom hoặc vô hiệu hóa Advisor đi qua kiểm tra phụ thuộc. Manager phải xử lý giữ chỗ, lịch hẹn hoặc khách đang phục vụ trước khi tiếp tục tại những nơi có ràng buộc này.

## Luyện tập và đánh giá

Advisor chọn kịch bản hoặc mở từ bài giao, gửi lượt đầu, tiếp tục bằng chat/Voice và kết thúc. Backend lưu checkpoint/transcript, chạy evaluator, giữ draft và evidence. Manager duyệt hoặc điều chỉnh có lý do; hệ thống giữ bản gốc và audit. Attempt được liên kết với bài giao thì mới cập nhật tiến độ bài đó. Targeted practice dùng tiêu chí đã có bằng chứng của phiên gốc.

## AI và CRM

Copilot Advisor phân tích yêu cầu, truy hồi dense/BM25, chọn chứng cứ, sinh câu trả lời và kiểm tra nguồn. Tra cứu CRM dùng dữ liệu hội thoại sau kiểm tra ownership. Gợi ý phản hồi lưu như draft, Advisor quyết định gửi và có thể tắt tính năng. API legacy `/chat` trả kết quả minh họa. Trợ lý tri thức riêng cho Customer/Manager là khoảng trống.

## Notification và audit

Luồng nghiệp vụ chọn người nhận, ghi thông báo và outbox trong giao dịch hỗ trợ. Live chuyển thay đổi đúng audience, frontend tải lại dữ liệu. Dấu đọc/chưa đọc và ẩn được lưu theo user. Lịch sử quản trị ghi actor, resource, trước/sau và timestamp đối với các thao tác đã nâng cấp.
