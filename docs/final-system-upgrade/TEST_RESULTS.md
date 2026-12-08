# Kết quả kiểm thử ngày 03/12/2026

**PASS** đã chạy và đạt. **FAIL** đã chạy và phát hiện lỗi. **BLOCKED** thiếu môi trường, quyền hoặc dịch vụ. **NOT TESTED** chưa thực thi.

## Kiểm thử tự động

- **Baseline Python · FAIL.** 1.359 đạt, 1 lỗi ở đối chiếu preflight định danh capture Copilot, 9 bỏ qua. Ca này đạt trong lần chạy lại sau khi chuẩn hóa dữ liệu cấu hình JSON.
- **Python cuối · PASS.** `python -m pytest -q -rs` ghi nhận 1.371 đạt, 0 lỗi và 10 bỏ qua trong lần chạy local. Có bộ API/SQL cho lịch hẹn cạnh tranh, giữ chỗ, phạm vi Advisor/Customer, ca tuần, khoảng nghỉ, showroom, thu hồi phiên, thông báo cá nhân, migration dữ liệu notification cũ và kiểm tra đoạn trích thuộc đúng nguồn.
- **Backend lint · PASS.** `ruff check src tests`, đúng phạm vi pipeline hiện tại.
- **Frontend · PASS.** `npm run lint`, 86/86 Node tests và `npm run build` trên working tree bàn giao. Entry JS 274,63 kB, 85,29 kB gzip. Entry CSS 129,79 kB, 20,54 kB gzip.
- **Retrieval · PASS.** 35/35 ca áp dụng, 5/5 ca phiên bản chính sách, recall@10 trung bình 100%. Chroma và embedding hash trên index tạm. [Cách chạy và giới hạn](AI_SYSTEM_REPORT.md)
- **Kiểm tra dữ liệu · PASS.** Database Chrome cô lập có 40 bảng ứng dụng, 4 trigger và 0 vi phạm FK theo `PRAGMA foreign_key_check`. Bao gồm dữ liệu QA tạm; kiểm tra kho production nằm ngoài bằng chứng này.

## Chrome

- **Customer Portal · PASS, FastAPI và SQLite thật.** Đăng ký, cập nhật hồ sơ, ảnh, xe quan tâm, gửi yêu cầu, chat realtime, thông báo, giữ chỗ, bảo vệ khung giờ, đổi lịch, hủy lịch và đổi mật khẩu. Kiểm tra tràn ngang ở 768 và 390 px. Ca trạng thái showroom rỗng dùng phản hồi được kiểm soát.
- **Admin · PASS, FastAPI và SQLite thật.** Tài khoản, đổi tên, tạo Advisor, giao bài, phân trang/lọc nhật ký, trạng thái lỗi, showroom, bảo vệ xóa và xem hồ sơ Advisor. Kiểm tra viewport 1440, 1280, 1024, 768 và 390 px qua các bước trong suite.
- **Quản trị lịch và thông báo · PASS, FastAPI và SQLite thật.** Tạo/sửa/đóng ca, vô hiệu hóa/khôi phục tài khoản, đổi trạng thái đọc và xóa thông báo, kiểm tra tràn ngang tới 390 px.
- **Training UI · PASS với API mô phỏng.** Roleplay chat, targeted practice, ghi chú CRM, dẫn chứng và duyệt rubric. API thật được kiểm tra riêng trong bộ Python. Bằng chứng Chrome cho training ở 1440 và 390 px.
- Lần chạy Chrome đầu có hai **FAIL** do fixture có ca nhận khách ngoài giờ kiểm thử và số bản ghi audit không khớp phân trang. Sau khi chỉnh fixture cô lập, chạy lại đầy đủ bốn bộ và đạt.

## Phần chưa xác minh

- **BLOCKED** Hai ca dùng fixture `data/message_sales.docx`; fixture không có trong checkout. Bốn ca Windows thuộc nền tảng khác.
- **NOT TESTED** Voice bằng mic thật, model/judge cloud live, tải, Safari/iOS/Android, screen reader, SCA có dữ liệu registry cập nhật, diễn tập backup/restore và phạm vi lịch, đánh giá hoặc phân công theo Manager showroom. Kiểm tra bảo mật phòng thủ tập trung vào code, quyền đối tượng, kiểm tra đầu vào và các suite hiện có. Chưa có kết luận về trạng thái credentials ngoài repo.

## Kiểm thử bổ sung

- **PostgreSQL, pgvector và Redis · PASS.** Container QA tạo riêng chạy bộ pgvector, relay Redis và giới hạn Auth. Khởi tạo schema PostgreSQL có bảng quyền Manager và tùy chọn thông báo. PostgreSQL xác nhận đúng một lần đặt thành công khi hai khách đồng thời chọn cùng tư vấn viên và khung giờ. Bốn ca bỏ qua do thiếu dịch vụ ở bộ local đã đạt trong các lần chạy tích hợp riêng. Lần chạy gộp toàn bộ suite với container dừng trước khi có kết quả cuối.
- **CRM, quyền Manager và Training Plan · PASS.** API xác nhận hold và booking còn hiệu lực chặn vô hiệu hóa Customer. Sau khi hủy booking, tài khoản có thể vô hiệu hóa và khôi phục, phiên cũ hết hiệu lực, lịch hẹn đã hủy vẫn còn. Manager bị chặn đọc hoặc ghi ngoài showroom, kể cả sau khi quyền bị thu hồi. Kiểm tra trùng số điện thoại chuẩn hóa, kế hoạch chỉ lấy bài của đúng Advisor, tiến độ lấy từ phiên đánh giá thật và chặn sửa kế hoạch đã hoàn thành.
- **Kho tri thức · PASS qua API.** Admin xem được metadata, nội dung tài liệu, ngày hiệu lực và tình trạng chỉ mục. Customer và Manager showroom bị chặn. Lỗi kiểm tra index được báo mà không trả nội dung lỗi nội bộ.
- **Chrome quản lý theo showroom · PASS.** Tạo tài khoản, đổi mật khẩu lần đầu, xem showroom ở 390 px, thu hồi scope trong phiên đang đăng nhập, tạo Training Plan, lưu tùy chọn thông báo và xem nội dung Kho tri thức qua API thật.
