# Hiệu năng và độ ổn định

Đo ngày 04/12/2026 qua Playwright APIRequestContext trên loopback, một FastAPI worker, SQLite tạm sau khởi động. Mỗi mẫu đo đến lúc đọc xong HTTP body. p50/p95 theo thứ hạng làm tròn lên, đơn vị ms.

| Endpoint | Mẫu | p50 ms | p95 ms | HTTP |
|---|---:|---:|---:|---|
| GET /health | 35 | 0,62 | 1,29 | 35 × 200 |
| GET /api/v1/auth/session, chưa đăng nhập | 35 | 0,44 | 0,57 | 35 × 200 |
| GET /ready | 12 | 0,71 | 1,00 | 12 × 200 |
| GET /api/v1/copilot/admin/knowledge, quản lý | 20 | 12,09 | 12,66 | 20 × 200 |

- Vite build thành công. Bundle entry khoảng 275 kB chưa nén và 85 kB gzip theo log Vite. LCP, INP và tải trên mạng di động chưa được đo.
- Hai khách tranh slot chỉ có một bên thắng trên SQLite và PostgreSQL. Đó là kết quả nhất quán giao dịch. Throughput dưới tải cao chưa được đo.
- Redis, WebSocket, sự kiện chat/read receipt và thông báo chạy trong suite/Chrome. Chưa đo reconnect burst, độ trễ sự kiện đa worker hoặc CPU/RAM.
- Gate 3 thực hiện 35 ca truy xuất. Chưa thu phân phối thời gian riêng của truy xuất, thời gian token đầu, độ trễ provider, STT/TTS, chi phí hoặc profile truy vấn DB.
- Không chạy stress test production. Để nghiệm thu, cần đo cold/warm, tải đồng thời, p50/p95, tỷ lệ lỗi, retry và tài nguyên sau ngắt client trên môi trường QA.
