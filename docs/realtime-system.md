# Realtime trên VinFast AI-Sale

## Kiến trúc

Một WebSocket `/api/v1/live/ws` cho mỗi tab đã đăng nhập. Ứng dụng xác thực bằng cookie HttpOnly của phiên hiện có. Cookie được kiểm tra lại trong khi socket hoạt động. Mỗi kết nối có giới hạn kích thước gói, tần suất gửi lệnh, thời gian chờ heartbeat và hàng đợi nhận. Việc mất kết nối không ngăn người dùng gửi tin qua REST khi HTTP còn hoạt động.

Các thay đổi nghiệp vụ quan trọng ghi sự kiện cùng giao dịch SQL với bản ghi nghiệp vụ. Worker chỉ phân phối những giao dịch đã commit. Khi có Redis, worker ghi sự kiện báo cho worker khác đọc phần mới trong SQL. Redis cũng chuyển tín hiệu gõ phím giữa các worker. Nếu Redis gián đoạn, worker vẫn bắt kịp sự kiện bền vững từ SQL. Cách dùng Pub/Sub này dựa trên đặc tính giao nhận at-most-once của Redis. [Tài liệu Redis Pub/Sub](https://redis.io/docs/latest/develop/pubsub/)

Trình duyệt mở một kết nối dùng chung, kết nối lại với thời gian chờ tăng dần, tải sự kiện bị lỡ qua REST và loại bản lặp theo cursor. Màn hình nào đang mở tải lại dữ liệu của màn hình đó. Chat vẫn dùng REST để gửi, đọc trang tin nhắn và xác nhận trạng thái. Dữ liệu giọng nói WebRTC tiếp tục dùng đường dẫn hiện tại.

Event có `event_id`, `event_type`, `timestamp`, `recipient`, `entity_type`, `entity_id`, `version`, `cursor` và `payload`. Payload chỉ mang loại trạng thái hoặc số thứ tự cần tải lại. Sự kiện hội thoại chỉ đi đến người tham gia và được đối chiếu lại lúc gửi hoặc phát lại. Sự kiện quản lý đi theo vai trò quản lý hiện có. Mỗi bản phát lại xét quyền hiện tại, kể cả sau khi chuyển khách. Kênh riêng tự hình thành từ quyền trên máy chủ. Trình duyệt không đăng ký tên kênh tùy ý.

## Dữ liệu và API

SQLAlchemy tạo thêm `live_events`, `live_event_sequence`, `live_chat_receipts` và `live_advisor_presence` khi backend khởi động. Migration chỉ thêm bảng và chỉ mục. Các bảng khách hàng, hội thoại, tin nhắn và thông báo giữ cấu trúc hiện có. Bộ đếm trong SQL cấp cursor theo thứ tự giao dịch để quá trình phát lại không bỏ qua giao dịch commit muộn. Feed giữ tối đa khoảng 50.000 sự kiện gần nhất. Sau khi cursor hết hạn, giao diện quay về đọc trạng thái hiện tại qua REST. Thông báo đã lưu và tin nhắn vẫn nằm trong các bảng nghiệp vụ.

- `GET /api/v1/live/events?after=<cursor>` đọc lại lô sự kiện trong phạm vi tài khoản.
- `GET /api/v1/live/chat` trả các hội thoại và số tin chưa đọc của khách đã đăng nhập. `GET|POST /api/v1/live/chat/{conversation_id}` tải lịch sử hoặc gửi tin. Gửi lại một `request_id` giữ cùng bản ghi tin. `GET|POST /api/v1/live/chat/{conversation_id}/receipt` đọc hoặc cập nhật mốc đã nhận và đã xem.
- `GET /api/v1/live/presence` và `GET /api/v1/live/manager-summary` cần vai trò quản lý. `POST /api/v1/live/announce` gửi thông báo lưu SQL đến một tư vấn viên đang hoạt động.
- `GET /api/v1/sales-copilot/notifications` hỗ trợ phân trang và lọc. `GET /api/v1/sales-copilot/notifications/unread-count`, `PATCH /api/v1/sales-copilot/notifications/read-all` và `PATCH /api/v1/sales-copilot/notifications/{id}/read` đồng bộ trạng thái thông báo giữa các tab.
- `GET /api/v1/live/health` trả tình trạng relay SQL và Redis. Sau khi khởi động cần chờ relay SQL đọc lượt đầu.

### Sự kiện

- `notification.changed` khi nhận thông báo hoặc cập nhật trạng thái đọc.
- `chat.message`, `chat.receipt` và `chat.typing` cho hội thoại. Tín hiệu gõ phím là tạm thời.
- `crm.changed`, `lead.created`, `lead.transferred` và `agenda.changed` cho hồ sơ, tiếp nhận và chuyển khách, lịch hẹn và công việc. Điều kiện phân công khách giữ theo nghiệp vụ hiện có.
- `practice.changed` cho bắt đầu, phiên đang luyện, transcript, chấm điểm, kết quả, duyệt và bài được giao. Bản đánh giá vẫn được lưu trước khi màn hình cập nhật.
- `manager.changed` và `presence.changed` cho số liệu, tài khoản tư vấn viên mới, hàng đợi duyệt, kiểm toán và trạng thái tư vấn viên. Trạng thái hoạt động do ứng dụng gửi riêng, theo từng thiết bị, hết hạn nếu mất heartbeat.

### Thay đổi trong repo

- Backend mới nằm trong `src/realtime/`. Phần tích hợp nằm trong `src/main.py`, `src/api/auth.py`, `src/api/sales_copilot.py`, các repository CRM, xác thực, kiểm toán, luyện tập và checkpoint cùng dịch vụ lịch.
- Web dùng `frontend/src/realtime/`, `frontend/src/api/liveApi.js` và `CustomerPortalChat`. Đã nối trang đăng nhập, chuông thông báo, CRM, Dashboard, phòng luyện và giao diện quản lý. Đường dẫn sâu của thông báo trò chuyện, lịch hẹn và kết quả trỏ về chức năng tương ứng.
- Cấu hình nằm trong `requirements.txt`, `requirements.lock`, Docker, các tệp Compose và các tệp môi trường mẫu. Next.js và Caddy chuyển tiếp WebSocket cùng origin.
- Kiểm thử bổ sung trong `tests/test_api/test_live.py`, `tests/test_integrations/test_live_redis.py` và `frontend/tests/liveClient.test.mjs`.

## Chạy cục bộ

1. Cài dependency Python từ `requirements.lock` và dependency frontend hiện có.
2. Dùng `docker compose up --build` để chạy frontend, backend, PostgreSQL và Redis trên mạng nội bộ của Compose. Redis không mở cổng ra ngoài. Hoặc chạy backend bằng `uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --ws-max-size 16384` và chạy `npm run dev` trong `frontend` theo cấu hình cục bộ của dự án.
3. Nếu chạy Redis riêng, đặt `LIVE_REDIS_URL` tới máy chủ Redis và tùy chọn `LIVE_REDIS_CHANNEL` để phân vùng theo môi trường. Nếu chạy frontend với backend ở cổng khác, đặt `AI_SALE_BACKEND_UPSTREAM` trước khi chạy Next.js.
4. Khách tạo tài khoản, đăng nhập rồi đặt lịch trong cổng khách để hội thoại liên kết theo danh tính đã xác thực. Hội thoại đặt lịch ẩn danh cũ tiếp tục thuộc quy trình CRM của tư vấn viên.

## Triển khai production

- Giữ ứng dụng và WebSocket trên cùng origin HTTPS, giữ cookie Secure và khai báo đúng `CORS_ORIGINS`. Reverse proxy cần chuyển tiếp WebSocket Upgrade. Trỏ backend, các worker và job vào cùng PostgreSQL.
- Compose production và Render nhận `LIVE_REDIS_URL` từ biến bí mật. Khi dùng nhiều instance, trỏ tới Redis riêng có xác thực hoặc TLS và tách `LIVE_REDIS_CHANNEL` giữa các môi trường. Một instance có thể chạy với Redis tắt. Probe relay tại `/api/v1/live/health`; trạng thái `degraded` báo Redis gián đoạn trong khi SQL vẫn phục hồi được các thay đổi đã lưu.
- Bản triển khai hiện đặt một worker cho mỗi container. Đường dẫn gọi thoại hiện tại có trạng thái cục bộ của cuộc gọi. Cần giữ định tuyến cuộc gọi theo cùng instance trước khi tăng số instance. Thiết lập phân phối CRM qua Redis không thay thế việc đó.
- Bản này thay đổi mã và cấu hình trong repo. Chưa triển khai lên máy chủ.

## Kiểm thử và giới hạn

- Backend kiểm tra bằng FastAPI và SQLite thực, bao gồm quyền theo cookie, origin, hai kết nối một tài khoản, gửi lặp, xác nhận đã đọc, chuyển khách, tạo lịch đồng thời, rollback và phát lại. Kiểm thử Redis dùng hai worker và cùng kho SQL, xác nhận cả phân phối tín hiệu gõ phím và việc bắt kịp dữ liệu sau khi broker của một worker ngừng nghe.
- Chromium kiểm tra một tài khoản khách, một tài khoản tư vấn viên và tab thứ hai của tư vấn viên. Tin nhắn hai chiều, chuông thông báo và số chưa đọc được kiểm thử qua HTTP/WebSocket, SQLite và Redis thật.
- Repo chưa có ứng dụng React Native/Expo hoặc đăng ký thiết bị push. Web hoạt động khi người dùng mở ứng dụng, gồm trình duyệt trên điện thoại. Push nền, quy trình xét duyệt hoặc từ chối tài khoản, và thao tác sửa showroom chưa có luồng nghiệp vụ để nối.
- Chưa xác nhận Docker/Render đang vận hành, chạy migration trên PostgreSQL triển khai, gọi nhà cung cấp AI thật hoặc thử tải nhiều người dùng. Chưa chạy lại toàn bộ luồng thoại trên nhiều instance.

### Kết quả kiểm thử

- Toàn bộ suite Python có Redis cục bộ. 1.272 đạt, 7 bỏ qua và 0 lỗi. Sau khi giới hạn các trường lịch hẹn trả về cho khách, nhóm API realtime được chạy lại với 6 ca đạt.
- Suite JavaScript. 112 đạt và 0 lỗi. ESLint, Vite build và Ruff trên phần Python realtime đều đạt. Vite vẫn báo cảnh báo kích thước gói JavaScript.
- Chromium. Luồng chat với hai tài khoản, hai tab tư vấn viên và cổng khách ở 390 px đạt với backend, SQLite và Redis thật. Chạy lại các luồng Dashboard, đánh giá, luyện lại, đề xuất lịch và duyệt bài bằng bộ kiểm thử giao diện hiện có cũng đạt.
- `docker compose config --quiet` đạt cho cấu hình phát triển và production. Việc này xác minh cấu hình Compose. Docker daemon và dịch vụ triển khai chưa được chạy trong lượt kiểm thử này.
