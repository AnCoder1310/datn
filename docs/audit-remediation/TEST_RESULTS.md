# Kết quả kiểm thử Sprint 0 và Sprint 1

Ngày đối chiếu theo giờ Việt Nam 03/12/2026. Baseline từ commit `620b6d5`. Test chạy bằng Python 3.11 và Node 24, dùng SQLite tạm, cấu hình embedding hash và dữ liệu tổng hợp. Lần chạy Sprint 1 dùng thêm Redis 7 trong container tạm chỉ bind loopback. Container được dừng khi kiểm thử kết thúc.

| Kiểm tra | Baseline | Sau Sprint 1 |
| --- | --- | --- |
| Python regression | 1.349 đạt, 8 bỏ qua, 0 thất bại | 1.359 đạt, 7 bỏ qua, 0 thất bại |
| Node regression | 122/122 đạt | 122/122 đạt |
| Vite build | Đạt, cảnh báo chunk lớn | Đạt, cảnh báo chunk lớn |
| Ruff toàn backend và tests | 26 lỗi | 26 lỗi |
| Ruff trên các module Auth, redaction, PII và script liên quan được kiểm tra riêng | Không chạy riêng | Đạt |
| ESLint frontend | 1 lỗi import `Car` không dùng | 1 lỗi tương tự |
| Docker Compose dev/prod | Cả hai cấu hình parse thành công | Cả hai cấu hình parse thành công |
| Redis 7 cô lập | Bỏ qua bài tích hợp Redis | Event relay và hạn mức dùng chung của hai instance đều đạt |

## Kiểm chứng theo phát hiện

- **BUG-002 trước sửa.** Trên bản export cô lập của baseline, 9 lần login sai cùng username đều trả 401. **Sau sửa.** Fixture xác nhận lần thứ 9 trả 429, có `Retry-After` và không cấp cookie. Nguồn khác cho tài khoản đó và tài khoản khác tại nguồn đang thử vẫn đăng nhập được. Test riêng xác nhận hạn mức IP, đăng ký, hết cooldown, cạnh tranh nhiều lần gọi Redis, phiên hết hạn và logout. [Auth test](../../tests/test_api/test_auth.py) · [Redis throttle test](../../tests/test_services/test_auth_throttle.py)
- **BUG-003 trước sửa.** Hook baseline giữ nguyên token giả Groq trong prompt. **Sau sửa.** Fixture gồm token theo định dạng provider, cookie và cụm mật khẩu nhiều từ được che trước khi ghi. Bản submit và archive sử dụng bản đã che. Khi submit thất bại, bản chờ cũ được giữ. Không gọi dịch vụ upload thật. [Hook test](../../tests/test_scripts/test_log_hook.py) · [Submit test](../../tests/test_scripts/test_submit_log.py)
- **SEC-016 trước sửa.** Source chỉ có một khóa Fernet, đổi khóa trực tiếp không cho phép đọc ciphertext cũ. **Sau sửa.** Test dùng hai khóa sinh tại chỗ. Khóa trước đó đọc được ciphertext cũ, ciphertext mới chỉ mở được bằng khóa mới. [PII test](../../tests/test_sales_copilot/test_intelligence_v2.py)
- **SEC-017 trước sửa.** Auth 422 trả trường `input` hoặc tên trường do người dùng cung cấp trong các fixture đã tái hiện. Route chat cũ chuyển message exception vào `detail`. **Sau sửa.** Các fixture credential, sai schema và exception không xuất hiện trong response. [Auth test](../../tests/test_api/test_auth.py) · [Route test](../../tests/test_api/test_routes.py)
- **Phân quyền và nghiệp vụ.** Test xác nhận customer không thể tự gán vai trò manager hay đổi advisor. Các bộ showroom, phân công, đặt lịch, ownership của dữ liệu và WebSocket đều nằm trong regression suite. Chưa chạy với hạ tầng live.
- **Bundle.** So 9 giá trị cấu hình cục bộ thuộc các trường credential với 3 tệp HTML/JS trong build, không có khớp nguyên văn. Đây là phép kiểm tra có phạm vi theo các giá trị cục bộ, không đại diện cho mọi dạng encoding hoặc secret từng xuất hiện lịch sử.

## Ca bỏ qua và phạm vi còn lại

- 1 ca cần PostgreSQL/pgvector tạm.
- 2 ca thiếu fixture Word.
- 4 ca riêng cho Windows.
- Compose mới được xác minh cấu hình. Chưa nghiệm thu Docker full stack, proxy staging, PostgreSQL, Voice bằng mic thật hoặc AI provider live trong đợt này.
- Gate lint chưa xanh ở mức dự án. Hai kết quả lint đỏ được giữ ở backlog Sprint 6.

## Kiểm tra bổ sung Sprint 1 và Sprint 2

- Suite Python sau khi nối cấu hình Voice ghi nhận **1.360 đạt, 9 bỏ qua**. Lần này không gắn Redis và pgvector. Sau khi bổ sung kiểm thử rollback với ciphertext rỗng, suite Auth và xoay khóa SQLite mục tiêu chạy lại **14/14 đạt**. Không cộng số giữa hai lần chạy. Node **122/122 đạt**.
- Compose parse với overlay Voice thành công ở cấu hình dev và prod. Backend dev vẫn giữ mạng mặc định. Ollama không publish cổng ra host.
- Smoke native với một mẫu PCM 16 kHz tổng hợp qua model thật đã xác nhận Whisper (5,53 giây), Qwen/Ollama có output đúng schema (6,49 giây), VieNeu phát MP3 cho preset nam (1,86 giây) và nữ (1,71 giây). Whisper nhận nhầm “pin” thành “tin”. Đây là lần đo một mẫu và có thời gian nạp model. Ba nhãn accent được trả về nhưng chưa đo độ chính xác vùng miền.
- HTTP/SSE trên macOS, với model thật và hai mẫu PCM tổng hợp, chạy hết hai lượt trong 44,02 giây và 28,76 giây. Hai lượt có transcript và MP3. Đã xác minh URL audio không phát lại lần hai và cả hai lượt được giữ trong SQLite tạm.
- Image Voice Linux ARM64 build thành công, `pip check` sạch. Bản cache symlink ban đầu lỗi khi ONNX Runtime đọc external tensor. Sau khi tạo cache với graph và tensor thực nằm cùng thư mục, VieNeu nạp được trong container. Compose dev/prod với overlay đều parse thành công.
- Bộ kiểm thử mục tiêu mới nhất cho Auth, dịch vụ thoại và chuẩn bị model có **28/28 đạt**.
- HTTP/SSE vào backend Docker qua frontend loopback cũng hoàn thành một lượt với WAV tổng hợp, phát MP3 218.880 byte, chặn phát lần hai và giữ transcript khi kết thúc. Tổng 189,35 giây trên Docker CPU cho lần đo này. Đây là độ trễ cần xử lý trước khi phát hành Voice, chưa có phân vị.
- Trên working tree có các chỉnh sửa song song ngoài phạm vi phần Voice, Ruff, ESLint, build và Node đều đạt. Full Python của lần chạy kết hợp ghi nhận **1.365 đạt, 1 thất bại, 9 bỏ qua**. Ca thất bại kiểm tra chuyển khách giữa showroom. Chạy mục tiêu lại trên phiên bản test hiện tại đạt 2/2. Không có lần full-suite xanh trên bản kết hợp để thay thế kết quả trên.
- Chưa có nghiệm thu mic thật, chất lượng giọng và độ bền cuộc gọi trên trình duyệt. Môi trường QA localhost sử dụng tài khoản cùng SQLite tạm và tự tắt. Kết quả synthetic hiện tại chưa được dùng để mở Sprint 3.
