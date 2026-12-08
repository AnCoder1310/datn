# Audit hệ thống VinFast AI Sales Enablement

**Ngày 03/12/2026 · Trạng thái chưa đạt đủ điều kiện nghiệm thu toàn hệ thống**

Đợt này làm việc trong repo AI-Sale, nhánh `main`, tại commit `620b6d5`. Working tree đã có sửa đổi về Auth, PII, logging và cấu hình trước đợt này. Trong quá trình audit cũng có sửa đổi song song ở phần đóng gói Voice. Các tài liệu và thay đổi đó được giữ trong workspace. Kiểm thử dùng SQLite và index tạm, cùng tài khoản kiểm thử khi cần đăng nhập.

## Kiến trúc và bề mặt chức năng

- React/Vite điều hướng theo phiên đăng nhập. Các bề mặt nghiệp vụ gồm quản lý đội ngũ, showroom, danh bạ khách, giao bài và duyệt điểm cho quản lý. Advisor có Copilot, CRM, lịch hẹn, Kho kiến thức, luyện tập và hồ sơ. Customer có hồ sơ, danh mục xe, xe lưu, hội thoại, tư vấn và đặt lịch.
- FastAPI tổ chức thành Auth, Copilot, Sales Copilot, Practice, Manager và Live. Các lớp chính gồm service nghiệp vụ, repository SQL, LangGraph, bộ truy hồi Chroma/pgvector và outbox realtime.
- SQLite/Vite/Chrome cô lập cho bằng chứng kiểm thử ứng dụng. PostgreSQL/pgvector, Redis và các bộ cung cấp AI có yêu cầu kiểm chứng riêng. Bản audit này không thao tác với cơ sở dữ liệu production.

## Kết quả kiểm tra và triển khai

- **Tài khoản và quan hệ** — bổ sung vòng đời tài khoản Advisor, thu hồi phiên đăng nhập, chặn khi còn khách đang phục vụ, giữ chỗ hoặc lịch hẹn tương lai. Các lần tạo, sửa tên và đổi trạng thái có audit.
- **Showroom và booking** — thêm kiểm tra trùng tên/địa chỉ. Chặn tạm dừng showroom khi còn giữ chỗ hoặc lịch hẹn có hiệu lực. Lưu thay đổi thông tin và thành viên.
- **Giờ làm việc** — quản lý ca tuần và khoảng nghỉ tại Tài khoản. API dùng cùng bảng, quy tắc thời gian và khóa với booking. Ca đóng được giữ lại và có thể mở lại.
- **Thông báo** — bổ sung đánh dấu chưa đọc, xóa cá nhân và xóa hàng loạt thông báo đã đọc. Xóa chỉ ẩn ở danh sách cá nhân và giữ khóa chống gửi lặp.
- **AI và trải nghiệm** — sửa lỗi nạp tùy chọn draft, ghép đúng tài liệu với đoạn trích, khôi phục benchmark retrieval, chuyển hộp thoại dùng chung sang dialog gốc, chia bundle theo màn hình và bổ sung cổng frontend trong CI.
- Bổ sung tài khoản Manager theo showroom và màn cấp, thu hồi phạm vi. Vòng đời Customer có kiểm tra lịch hẹn, thu hồi phiên và audit. Training Plan liên kết bài luyện, tự tính tiến độ và lưu trữ sau hoàn thành. Tùy chọn thông báo áp dụng theo từng loại.
- Các phần Vehicle, quản trị và phát hành KB, Assistant theo vai trò, cấu hình AI và QA production vẫn thiếu hạng mục. Xem [vấn đề còn lại](REMAINING_ISSUES.md).

## Hồ sơ bàn giao

- Phạm vi dữ liệu và quyền. [Danh mục tài nguyên](RESOURCE_INVENTORY.md) · [Ma trận CRUD](CRUD_MATRIX.md) · [Ma trận quyền](PERMISSION_MATRIX.md)
- Hành vi và triển khai. [Luồng nghiệp vụ](BUSINESS_FLOW.md) · [Database](DATABASE_CHANGES.md) · [UI/UX](UI_UX_REPORT.md) · [AI](AI_SYSTEM_REPORT.md)
- Kết quả và nghiệm thu. [Lỗi đã sửa](BUG_FIX_REPORT.md) · [Kiểm thử](TEST_RESULTS.md) · [Vấn đề còn lại](REMAINING_ISSUES.md) · [Đánh giá cuối](FINAL_SCORE.md)
