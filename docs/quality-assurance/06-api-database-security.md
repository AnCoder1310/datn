# API, dữ liệu và kiểm tra bảo vệ

Phạm vi là source, OpenAPI local, các bộ test phòng thủ và PostgreSQL/Redis/SQLite cô lập.

| Hạng mục | Bằng chứng và trạng thái |
|---|---|
| Hợp đồng API | OpenAPI 3.1.0 có 152 paths, 178 operations. Các đường chính nối UI và API qua Chrome. Một số 409/403 được quyết định bởi nghiệp vụ. Chưa đối chiếu động đủ 178 operations. |
| FK, index và orphan | Đọc DB Chrome sau ca chạy. Có 47 bảng, 40 index do ứng dụng khai báo, 4 trigger. PRAGMA integrity_check trả ok, foreign_key_check không trả dòng lỗi. Kết quả áp dụng DB QA và FK đã khai báo. |
| Transaction và đồng thời | Hold/booking, đổi và hủy có DB thật. PostgreSQL tranh slot đạt, pgvector chạy thật. Bài giao có thể có hai phiên đang mở, QA-01. [Appointment guards](../../src/integrations/appointment_guards.py) |
| RBAC và ownership | VERIFIED cho quản lý, tư vấn viên, khách và quản lý showroom trong ca auth, lịch, profile, review, kho tri thức, thông báo và showroom scope. Quyền API được quyết định tại server. |
| SQL injection | Rà SQLAlchemy và các truy vấn chính về booking và nguồn. Phạm vi động giới hạn ở suite phòng thủ đã chạy. |
| Cookie, CORS và CSRF | Source có HttpOnly, SameSite=Lax, cấu hình production bắt Secure. WebSocket kiểm Origin, CORS theo allowlist cấu hình. HTTPS, domain cookie và CSRF qua reverse proxy production BLOCKED. [Auth](../../src/api/auth.py) · [App](../../src/main.py) · [Realtime](../../src/realtime/api.py) |
| XSS và tệp | Phạm vi nhập chính gồm TXT/Markdown qua form kho và dữ liệu ảnh avatar qua API. React render văn bản, schema bắt HTTPS cho link nguồn xuất bản. CSP thực tế và mọi đường nhập nội dung chưa kiểm đủ. |
| Rate limit và secret | Đăng nhập/đăng ký có throttle memory/Redis. Copilot có giới hạn riêng. Quản lý secret, log production và quota provider BLOCKED. |
| Migration, khôi phục | Code có ensure schema và migration cho một số bảng. Đã chạy DB sạch. Cập nhật và rollback từ snapshot production, phục hồi hỏng chỉ mục BLOCKED. |

Chưa phát hiện P0 trong phạm vi chạy. Môi trường production chưa đủ bằng chứng để ký nghiệm thu bảo mật.
