# Báo cáo UI/UX

- **Tài khoản.** Bảng quản trị hiển thị trạng thái tài khoản riêng với trạng thái online, lọc được theo trạng thái và showroom, giữ tìm kiếm/sắp xếp/phân trang. Hộp thoại xác nhận vô hiệu hóa giải thích việc kết thúc phiên đăng nhập. Lỗi bàn giao, lịch hẹn hoặc giữ chỗ hiện từ backend.
- **Lịch làm việc.** Quản lý mở từ hàng tư vấn viên trong Tài khoản. Hai bảng phân biệt ca tuần và khoảng nghỉ, với nút thêm, sửa, đóng hoặc mở lại theo trạng thái. Form ghi múi giờ Việt Nam, yêu cầu showroom hoạt động được phân công. Xóa/đóng có xác nhận. Màn hình phản hồi khi trùng lịch hoặc khi xác nhận thay đổi thành công.
- **Thông báo.** Bảng thông báo có nút đánh dấu chưa đọc, xóa từng thông báo và xóa các thông báo đã đọc. Hành động đọc và hành động xóa nằm ở nút riêng, với nhãn theo tiêu đề. Xóa hàng loạt có xác nhận.
- **Hộp thoại.** Modal dùng chung chuyển sang native `dialog` với tiêu đề liên kết, Escape, focus trong hộp thoại và trả focus theo cơ chế trình duyệt. Giữ click nền để đóng và giới hạn chiều cao theo viewport.
- **Hiệu năng.** Vite tách màn hình theo vai trò và chức năng. JS entry từ 859,25 xuống 271,31 kB, gzip từ 233,43 xuống 84,16 kB. CSS entry từ 420,33 xuống 129,79 kB. Kích thước màn hình tải sau nằm trong [kết quả kiểm thử](TEST_RESULTS.md).
- **Phạm vi.** Giữ hệ thống màu, typography và thành phần hiện có. Admin có màn kho tri thức để xem tài liệu và trạng thái chỉ mục, màn cấp hoặc thu hồi quản lý theo showroom, và màn Training Plan trong Giao bài. Quản lý xe và cập nhật tài liệu vẫn chưa có màn CRUD. Các phép đo kích thước là build output; chưa đo Web Vitals hoặc trình đọc màn hình.

Màn hình được kiểm thử trình duyệt và kích thước viewport ghi tại [Test results](TEST_RESULTS.md).
