# Kiến trúc thực tế

Đối tượng kiểm định ngày 04/12/2026 là bản làm việc AI-Sale, HEAD 620b6d5642097c791dece56cef2998b78aaaf1fe, có 104 mục thay đổi hoặc chưa theo dõi tại lúc chụp trạng thái. Các bài chạy dùng bản sao cô lập, bỏ cấu hình và DB vận hành. Kiểm định dùng bốn nhãn IMPLEMENTED, VERIFIED, FAILED, BLOCKED. VERIFIED chỉ áp dụng đúng nhánh và điều kiện của bằng chứng ghi kèm.

## Đường đi theo tầng

| Tầng | Hiện thực và luồng dữ liệu | Đối chiếu |
|---|---|---|
| Web | React/Vite. App chọn màn hình theo phiên, vai trò và state. Trang quản lý, cổng khách, workspace tư vấn viên và phòng luyện gọi API tập trung qua module trong frontend/src/api. | VERIFIED cho build và các luồng Chrome ở báo cáo 07. Điều hướng Back giữa các tab FAILED. [App](../../frontend/src/App.jsx) |
| HTTP | FastAPI ở src/main.py gắn auth, Copilot, sales-copilot, live, practice và manager dưới /api/v1. OpenAPI 3.1.0 của ứng dụng QA có 152 đường dẫn, 178 HTTP operations. WebSocket được kiểm riêng. | VERIFIED cho xuất OpenAPI và nhóm API chạy thử. [Điểm khởi động](../../src/main.py) |
| Nghiệp vụ | Auth bảo vệ phiên, CustomerPortal giữ/chốt lịch, LeadAssignment phân công, RecordedPracticeService điều phối phiên luyện, Copilot query kiểm ownership, ngân sách và stream. | VERIFIED một phần. Start lại bài tập tạo hai phiên. [Dịch vụ luyện](../../src/services/recorded_practice.py) · [Cổng khách](../../src/services/customer_portal.py) |
| AI và RAG | LangGraph điều phối tra cứu và luyện. Kho lập chỉ mục dense và BM25, gộp thứ hạng, chọn bằng chứng và kiểm phát biểu trước khi định dạng. Bộ chấm xử lý transcript, rubric, evidence và quyết định quản lý. | VERIFIED cho retrieval local và hợp đồng trong test. Provider thật bản hiện tại, Voice và hiệu quả huấn luyện BLOCKED. [Copilot](../../src/agents/copilot/graph.py) · [Knowledge](../../src/knowledge/publication.py) |
| Lưu trữ | SQLAlchemy repositories giữ phiên, nghiệp vụ và sự kiện. Chrome chạy SQLite. PostgreSQL/pgvector kiểm riêng. Tài liệu gốc đi từ corpus, bản duyệt nằm trong SQL và chỉ mục đã kiểm dẫn tới head phát hành. Avatar đi qua xử lý dữ liệu ảnh riêng. | VERIFIED cho DB cô lập và tích hợp hẹp. Khôi phục dữ liệu sau sự cố production BLOCKED. |
| Realtime | REST catch-up và WebSocket nối vào LiveHub, EventStore và Redis tùy cấu hình. | VERIFIED cho chat, thông báo, Redis probe và test client. [Realtime API](../../src/realtime/api.py) · [Hub](../../src/realtime/hub.py) |
| Triển khai | Dockerfile, Compose cho môi trường local, production và Voice. Có đường chạy STT/Voice local và cấu hình provider. | IMPLEMENTED. Docker phụ trợ đã chạy cho DB/Redis. FULL Compose, HTTPS, reverse proxy và Voice vật lý BLOCKED. [Triển khai](../deployment.md) |

## Sai lệch cần xử lý

- Tài liệu nghiệp vụ cũ còn ghi bảo vệ trực tiếp DB và ca làm là việc chờ. Mã hiện có trigger, ca làm, nghỉ và kiểm thử đồng thời. Cập nhật tài liệu theo từng backend. [Quy tắc cũ](../lead-booking-business-rules.md) · [Guard DB](../../src/integrations/appointment_guards.py)
- Đường đặt lịch portal và form public cũ hiện cùng tồn tại. Portal có chọn/giữ slot, form public có thể tạo yêu cầu và hàng chờ. Đây là hai luồng có mục đích khác nhau. Các ca thử và thông báo phải gọi đúng đường. [Router sales](../../src/api/sales_copilot.py)
- Trang kiến thức tư vấn viên, tra cứu tại workspace khách và nguồn Copilot là ba diện đọc có hợp đồng khác nhau. Luồng xuất bản dùng chỉ mục phát hành. Mức đồng nhất giữa thông tin ở các màn hình và dữ liệu xe hiện vẫn cần test chéo.
