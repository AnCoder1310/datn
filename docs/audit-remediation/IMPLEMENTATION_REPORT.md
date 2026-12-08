# Báo cáo triển khai audit VinFast AI Sales

## 1. Tóm tắt

Đã hoàn thành baseline Sprint 0 và các điều kiện kiểm thử Sprint 1. Sprint 2 đã triển khai phần đóng gói Voice, còn nghiệm thu bằng mic thật. Repo `main` tại `620b6d5642097c791dece56cef2998b78aaaf1fe` bắt đầu với working tree sạch trong AI-Sale. Không commit, push, deploy, gọi nhà cung cấp bằng key đã chia sẻ hoặc ghi dữ liệu production.

Đã xác minh giới hạn đăng nhập/đăng ký, loại bỏ input bí mật khỏi lỗi Auth, che thông tin xác thực trong các đường ghi log thuộc dự án và hỗ trợ xoay khóa PII đọc được ciphertext cũ. Việc thu hồi khóa, xử lý log lịch sử và xoay khóa dữ liệu thật còn chờ nghiệm thu vận hành.

## 2. Đối chiếu audit

[Danh mục trạng thái từng phát hiện](REMEDIATION_BACKLOG.md) liên kết phạm vi, file và tiêu chí đóng. Báo cáo và inventory gốc nằm tại `../VinFast-Audit-2026-12-02/` tính từ thư mục gốc repo trong workspace hiện tại.

## 3. Thay đổi theo sprint

**Sprint 0.** Chạy lại Python, Node, Ruff, ESLint, Vite build và kiểm tra Compose qua env mẫu. Bộ test API kiểm tra đăng nhập, phân vai, hồ sơ, showroom, đặt lịch và API AI. Baseline không cho thấy lỗi gây mất dữ liệu trong phạm vi sửa. Giữ nguyên lỗi lint toàn dự án làm mốc Sprint 6. [Kết quả](TEST_RESULTS.md)

**Sprint 1.** Đối chiếu handler theo phiên, quyền và ownership. Hệ thống dùng vai trò `manager` cho màn hình Admin. Cookie phiên là token opaque được hash phía server với TTL, không có JWT hoặc refresh token cần chuyển đổi. Giữ tạo advisor chỉ dành cho manager, tạo customer cấp vai trò từ server và phân quyền CRM/Practice theo chủ sở hữu.

**Sprint 2.** Thêm overlay Docker Voice với Ollama trên mạng nội bộ, runtime CPU, cache checkpoint mount chỉ đọc và biến URL/timeout. Giữ Whisper, classifier, Qwen và VieNeu của dự án. Docker chạy một lượt audio tổng hợp và lưu transcript. Mẫu hiện tại mất 189,35 giây. Mic thật chưa có kết quả và là tiêu chí trước khi chuyển sang Sprint 3. [Hướng dẫn Voice](../voice-mode.md)

## 4. Nguyên nhân, giải pháp và rủi ro

- **Auth.** Trước đây source không có hạn mức và xác minh PBKDF2 đồng bộ. Giờ login dùng 30 yêu cầu/phút theo nguồn và 8 lần/5 phút theo nguồn–tài khoản. Đăng ký dùng 10 yêu cầu/5 phút theo nguồn. Cửa sổ tự hết hạn và không khóa tài khoản toàn hệ thống. HTTP 429 có `Retry-After`. Username không tồn tại đi qua bước băm tương đương, còn PBKDF2 chạy trong nhóm worker giới hạn. Rủi ro cần staging là nhiều người dùng cùng IP NAT và proxy chuyển sai IP.
- **Bí mật.** Auth validation đã loại `input`, ngữ cảnh lỗi và tên trường thừa do người dùng đặt. Chat cũ trả lỗi chung khi LLM lỗi. Redaction áp dụng trước khi cắt prompt, dùng chung cho structured log, nhật ký thủ công/tự động và submit. Dừng ghi đường dẫn transcript, attachment và tham số tool trong prompt hook. Bản ghi cũ không được ghi đè. Các chữ ký bí mật kiểm thử dùng chuỗi fixture, không xác nhận trạng thái thu hồi tại provider.
- **Xoay khóa PII.** Khóa Fernet mặc định đã được bỏ trong source hiện tại. Nếu môi trường cũ từng dùng khóa đó, cần cấu hình khóa cũ khi chuyển phiên bản để tiếp tục đọc ciphertext. Thêm khóa trước đó làm dự phòng đọc, dùng khóa hiện hành cho mọi lần mã hóa mới. Test xác nhận bản cũ đọc được và khóa cũ không mở bản ghi mới. Lệnh kiểm tra và xoay trên bản sao SQLite đã đạt dry-run, kiểm tra chạy lại và rollback khi gặp record sai. Chưa chuyển dữ liệu thật.
- **Phân quyền.** Test HTTP, WebSocket, booking và repository kiểm tra các vai trò và quyền sở hữu. Test mới xác minh customer không tự cấp manager, sửa advisor hoặc chèn định danh khác vào hồ sơ. Mã 409 khi đăng ký trùng username vẫn theo hợp đồng hiện tại.

## 5. File thay đổi

- Voice Docker gồm `Dockerfile`, `.dockerignore`, `docker-compose.yml`, `docker-compose.voice.yml`, `src/services/local_voice_models.py` và `docs/voice-mode.md`. Xoay khóa thử gồm `scripts/rotate_customer_pii.py` và bài test tương ứng.
- Auth/backend gồm `src/api/auth.py`, `src/api/routes.py`, `src/main.py`, `src/config.py`, `src/models/auth.py`, `src/services/auth.py` và `src/services/auth_throttle.py`.
- Bảo vệ dữ liệu/log gồm `src/security.py`, `src/observability.py`, `src/services/customer_pii.py`, `src/services/scenario_generator.py`, `scripts/log_hook.py`, `scripts/log_antigravity.py`, `scripts/log_manual.py` và `scripts/submit_log.py`.
- Cấu hình mẫu gồm `.env.example`, `.env.prod.example`, `.env.render.example` và hai cấu hình Compose.
- Test gồm `tests/test_api/test_auth.py`, `tests/test_api/test_routes.py`, `tests/test_services/test_auth_throttle.py`, `tests/test_sales_copilot/test_intelligence_v2.py`, `tests/test_scripts/test_log_hook.py` và `tests/test_scripts/test_submit_log.py`.

## 6. API bị ảnh hưởng

`POST /api/v1/auth/login` và `POST /api/v1/auth/customers` bổ sung 429, cùng 503 khi Redis throttle đã cấu hình nhưng mất kết nối. Các endpoint Auth giữ status 422 và bỏ phần input/ctx của validation. Đổi mật khẩu xác thực độ dài ở đầu vào. `POST /api/v1/chat` giữ 500 và trả thông báo an toàn. Response thành công, cookie và routing giữ hợp đồng hiện tại.

## 7. Database

Không có thay đổi schema hoặc migration. Redis chỉ lưu bộ đếm với TTL và định danh đã hash. Test dùng SQLite và Redis cô lập, không chạy với production. Xoay khóa theo bước riêng bên dưới.

## 8. AI và frontend

Giữ provider, model, prompt nghiệp vụ và điểm rubric. Thay đổi ở AI chỉ là che lỗi provider của route chat cũ và log lỗi sinh kịch bản. Frontend đã có xử lý 429. Không thay đổi cách hiển thị, cấu trúc sidebar hoặc API client.

## 9. Bảo mật và secret

Rà soát `.env` cục bộ theo tên trường, các env mẫu, Docker, Compose, workflow và log. Không thấy các tên `.env` thực đã xét trong lịch sử Git reachable của checkout. Trường khóa PII mặc định nằm trong source. Không đưa giá trị credential vào báo cáo. Kiểm tra bundle và giới hạn của phép kiểm tra ghi ở [kết quả](TEST_RESULTS.md).

## 10. Kiểm thử và regression

[Kết quả](TEST_RESULTS.md) giữ số đo trước/sau và liệt kê ca bỏ qua. Bộ test toàn phần bao gồm đặt lịch xung đột, showroom, phân công, realtime, login, roleplay và Copilot. Kiểm chứng Redis dùng service thật, không dùng Redis production.

## 11. Vấn đề đang tồn tại và phạm vi hoãn

Đã kiểm tra Uvicorn dùng IP do proxy tin cậy cung cấp để tách hạn mức. Chưa xác minh proxy hạ tầng staging, PostgreSQL/pgvector, Voice bằng mic thật, benchmark AI hiện hành, hoặc CI toàn dự án. Đăng ký trùng còn trả 409 theo contract. Giới hạn một tiến trình bị reset khi process restart và dùng chung hạn mức cho máy sau cùng IP. [Backlog](REMEDIATION_BACKLOG.md)

## 12. Triển khai và rollback

1. Kiểm tra proxy: chỉ đặt `FORWARDED_ALLOW_IPS` cho địa chỉ hoặc CIDR dành riêng của reverse proxy đã kiểm chứng. Không để backend tiếp nhận forwarding từ mạng không tin cậy. Xác nhận hai khách qua proxy nhận hai ngân sách riêng trước khi phát hành.
2. Khi chạy nhiều worker, dùng `AUTH_RATE_LIMIT_REDIS_URL` cùng một Redis cho các worker của môi trường đó, tách DB Redis giữa các môi trường. Redis là cấu hình tùy chọn cho một worker. Khi đã bật mà Redis mất kết nối, login/register trả 503 và phiên đang có tiếp tục dùng kho phiên.
3. Với PII, kiểm kê ciphertext và backup trước. Đặt khóa mới ở `SALES_PII_KEY`, khóa dùng để tạo ciphertext cũ ở `SALES_PII_PREVIOUS_KEY`. Với bản sao SQLite cô lập, chạy `python -m scripts.rotate_customer_pii --sqlite-copy /đường/dẫn/bản-sao.db` để kiểm trước, rồi mới thêm `--apply` trên bản sao. Với PostgreSQL, diễn tập riêng trên staging trước khi áp dụng lại. Chỉ bỏ khóa cũ sau khi đã mã hóa lại và xác minh toàn bộ ciphertext liên quan. Chưa thực hiện bước này.
4. Rollback ứng dụng hoặc Compose về phiên bản trước qua quy trình release. Nếu đã có ciphertext dùng khóa mới, chỉ dùng bản rollback hiểu cả hai khóa hoặc phục hồi snapshot đã diễn tập. Việc quay về code chỉ hiểu một khóa có thể khiến một phần dữ liệu đọc lỗi. Giữ bản backup và hai khóa trong secret store đến khi xác nhận.

## 13. Điểm dự án

**75/100 là điểm audit gần nhất.** Giữ mốc này cho đến khi có phép chấm lại đủ phạm vi. Sprint 1 cải thiện những hạng mục bảo mật đã kiểm chứng. Còn các điều kiện triển khai và kiểm thử ở backlog trước khi xét mốc 85/100.
