# Danh mục xử lý sau audit VinFast AI Sales

Sprint dùng theo yêu cầu triển khai mới. Đối chiếu báo cáo audit 02/12/2026 và source tại `620b6d5`. Chi tiết kiểm chứng nằm trong [kết quả kiểm thử](TEST_RESULTS.md).

| ID | Phát hiện | Sprint | Trạng thái | File liên quan hoặc đã đổi | Kiểm chứng và điều kiện đóng |
| --- | --- | --- | --- | --- | --- |
| BUG-001 | Thiếu runtime, model và Ollama trong cấu hình Voice Docker | 2 | IN_PROGRESS | `Dockerfile`, `docker-compose.voice.yml`, `src/services/local_voice_models.py` | Docker HTTP/SSE và một lượt WAV thật qua model đạt. Latency CPU 189,35 giây và nghiệm thu mic thật còn mở |
| BUG-002 | Đăng nhập/đăng ký thiếu hạn mức, PBKDF2 chạy trên event loop | 1 | VERIFIED | `src/api/auth.py`, `src/services/auth.py`, `src/services/auth_throttle.py` | API throttle, đồng thời và hết hạn trên Redis thật cô lập, test session và phân quyền đạt |
| BUG-003 | Prompt thô và credential xuất hiện trong chat | 1 | BLOCKED | `src/security.py`, `src/observability.py`, `scripts/log_*.py`, `scripts/submit_log.py` | Luồng ghi mới, submit và archive đã che fixture. Việc thu hồi các khóa có thể còn hiệu lực và xử lý bản log cũ cần người giữ quyền |
| BUG-004 | Benchmark import module đã bị bỏ | 3 | DEFERRED | `eval/retrieval_eval/run.py` | Nối pipeline hiện hành và chạy benchmark có ground truth |
| BUG-005 | Gợi ý trả lời tự bật lại sau reload | 4 | DEFERRED | `useCustomerWorkspace.js` | Tắt, tải lại và đối chiếu giá trị backend |
| BUG-006 | Readiness chỉ kiểm index Copilot | 6 | DEFERRED | `src/main.py`, Compose | Kiểm tra riêng liveness và tình trạng từng tính năng |
| BUG-007 | Advisory trong cây dependency frontend | 6 | DEFERRED | `frontend/package-lock.json` | Xác minh advisory hiện hành và đường tiếp xúc theo môi trường trước khi cập nhật tối thiểu |
| BUG-008 | Lint đỏ, CI thiếu bước FE và tích hợp | 6 | DEFERRED | `.github/workflows/ci.yml`, `Header.jsx` | Baseline và sau Sprint 1 vẫn 26 lỗi Ruff và 1 lỗi ESLint. Sửa ở sprint CI và chạy lại |
| BUG-009 | Hồ sơ advisor có trường chỉ nằm localStorage | 4 | DEFERRED | `ProfileView.jsx`, auth profile API | Đo reload và phiên trình duyệt khác |
| BUG-010 | Lọc từ khóa danh sách khách trong Python trước phân trang | 6 | DEFERRED | `public_lead_routing.py` | Dữ liệu tổng hợp đủ lớn và đối chiếu kết quả tìm không dấu |
| BUG-011 | Modal chung thiếu quản lý focus và aria | 4 | DEFERRED | `Modal.jsx` | Browser test bàn phím và focus restoration |
| BUG-012 | Một phần DDL chạy lúc startup | 5–6 | DEFERRED | `sales_copilot_repository.py`, tài liệu deployment | Migration versioned, PostgreSQL tạm và diễn tập rollback |
| BUG-013 | Chunk JS/CSS lớn | 4–6 | DEFERRED | `App.jsx`, Vite | So sánh bundle và tải mới theo vai trò |
| BUG-014 | Ngưỡng phần trăm quy về cùng mức 3/3 | 3 | DEFERRED | `advisor_qualification.py` | Xác nhận quy tắc nghiệp vụ và bộ rubric chuẩn |
| BUG-015 | Test hook gắn với tên origin và Git commit | 6 | DEFERRED | `tests/test_scripts/test_log_hook.py` | Test đạt trong checkout hiện tại. Bổ sung fixture Git độc lập để chạy từ bản export |
| SEC-016 | Khóa Fernet PII mặc định có trong lịch sử Git | 1 | BLOCKED | `src/config.py`, `customer_pii.py`, `scripts/rotate_customer_pii.py` | Đã bỏ fallback khỏi source hiện tại và thử xoay trên bản sao SQLite. Cần backup và xoay khóa thật nếu từng dùng giá trị mặc định |
| SEC-017 | Auth 422 và route chat cũ có thể đưa input hoặc lỗi nhà cung cấp vào phản hồi | 1 | VERIFIED | `src/api/auth.py`, `src/api/routes.py` | Thử fixture bí mật, lỗi provider, trường lạ và validation đầu vào |
| SEC-018 | Mã 409 đăng ký có thể tiết lộ username đã tồn tại | 1 | OPEN | `src/api/auth.py`, `LoginView.jsx` | Giữ hợp đồng đăng ký hiện tại, giảm lạm dụng bằng hạn mức. Đóng sau khi chốt luồng xác minh đăng ký |

## Việc vận hành cần xác minh trước khi phát hành

- Thu hồi/đổi OpenAI và Groq nếu còn hiệu lực. Chuỗi kiểu `AQ.` và chuỗi còn lại cần đối chiếu ở nơi đã cấp trước khi quyết định thu hồi. Vị trí phát hiện là hội thoại trước đó. Báo cáo chỉ ghi loại khóa và vị trí.
- Triển khai xoay khóa PII trên môi trường test có backup. Xác nhận phạm vi ciphertext đang dùng khóa mặc định và đường lui trước khi thực hiện trên dữ liệu thật.
- Ở staging, xác nhận reverse proxy chuyển đúng IP và Uvicorn chỉ tin địa chỉ proxy đã cấu hình. Nhiều worker cần Redis chung.
- Sprint 1 đạt tiêu chí kiểm thử trên môi trường cô lập. Các điều kiện triển khai trên vẫn chờ bằng chứng vận hành.
