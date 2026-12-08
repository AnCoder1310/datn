# Kịch bản E2E và hồi quy

Ngày 04/12/2026, bản mã làm việc tại HEAD 620b6d5. Chrome dùng frontend Vite build, FastAPI và dữ liệu tổng hợp trên SQLite cô lập. Ca AI dùng fixture khi được ghi rõ.

| ID | Tiền điều kiện và dữ liệu | Bước và kỳ vọng | Thực tế và bằng chứng |
|---|---|---|---|
| TEST 01 | Khách mới, username QA duy nhất | Đăng ký → pending → quản lý duyệt → đăng nhập | **FAIL theo luồng có duyệt**. Tự sử dụng sau đăng ký. Đăng ký/đăng nhập kỹ thuật PASS trong customerPortalWorkflows. QA-02. |
| TEST 02 | Cổng khách, xe và showroom QA | Tìm xe, chọn lái thử, đặt/đổi/hủy | **PASS**. UI đọc lại lịch và trạng thái, customerPortalWorkflows. |
| TEST 03 | Showroom, tư vấn viên có chuẩn/ca hoặc đầy tải | Chọn ứng viên phù hợp, đầy tải phải chờ và chỉ một khách thắng khi tranh giờ | **PASS**. assignmentWorkflows, showroom API và test_appointment_conflicts trên SQLite/PostgreSQL. |
| TEST 04 | Lịch và hội thoại thuộc quyền | Tư vấn viên thấy thông báo, lịch và hội thoại | **PASS** chat, thông báo và lịch/agenda trong browser/API. customerPortalWorkflows, test_live, agenda.test. |
| TEST 05 | Tư vấn viên, kho có tài liệu đúng dòng | Tra cứu thông số với nguồn phù hợp | **PASS** retrieval và hợp đồng LLM đã kịch bản. Provider thật **BLOCKED**. test_knowledge_publication và Gate 3 retrieval. |
| TEST 06 | Nguồn có mã, phiên bản và ngày | Citation mở đúng chunk. Trước hiệu lực không dùng nguồn | **PASS** API/graph Chroma với fixture model. Bộ câu trả lời live **BLOCKED**. |
| TEST 07 | Quản lý đúng role, advisor active | Giao bài, đọc trong danh sách advisor đích | **PASS** API và Chrome training. Sai advisor hoặc scenario bị chặn. |
| TEST 08 | Advisor có phiên luyện QA | Nhập lượt, persona phản hồi, kết thúc | **PASS** bộ test Roleplay và Chrome trên fixture. Provider thật **BLOCKED**. |
| TEST 09 | Phiên luyện có bằng chứng | Lưu transcript, chấm và đọc lại scorecard | **PASS** luồng lưu và đọc bằng chứng trong suite. Độ đồng thuận live hiện hành **BLOCKED**. |
| TEST 10 | Quản lý, attempt hoàn thành | Mở trích đoạn đúng, đổi điểm phải có lý do, duyệt một lần | **PASS** trainingWorkflows và test_recorded_practice. |
| TEST 11 | Advisor là chủ của phiên đủ điều kiện luyện lại | Xem kết quả, tạo lượt luyện lại gắn phiên gốc | **PASS** trainingWorkflows và test_targeted_training_owner_idempotency_and_rubric_comparison. |
| TEST 12 | Hai tài khoản và hai phạm vi quyền | Từ chối đọc/sửa bản ghi ngoài quyền | **PASS** phạm vi suite auth/practice/live/sales và scopedManagementWorkflows. |
| TEST 13 | Request lặp, chạy stream hoặc lỗi kết nối | Báo đúng lỗi, khôi phục và chỉ ghi một hiệu ứng khi gửi lặp | **FAIL một nhánh**. Cùng assignment start trả 201 hai lần, có hai liên kết SQL. Timeout, retry và tranh slot có ca PASS. QA-01. |

## Tổng hợp lượt chạy

- Backend toàn bộ **1.377 đạt, 0 lỗi, 10 skip** trong 63,65 giây. Bốn skip phụ thuộc PostgreSQL/pgvector/Redis chạy lại trong lượt dịch vụ thật cùng một ca throttle không phụ thuộc container. **5/5 ca** của lượt bổ sung đạt. Sáu skip còn lại là hai ca thiếu fixture message_sales.docx và bốn ca Windows trên host macOS.
- Frontend **86/86** ca Node đạt, ESLint và Vite build thành công.
- Chrome **8 nhóm**. Sáu nhóm đạt toàn bộ gồm cổng khách, quản lý, luyện tập, ca làm, quyền showroom và phân công. Hai nhóm có bước lỗi gồm colorWorkflows (tên nút đã đổi) và auditBrowser (Back). Ba bước focus, publish và responsive của auditBrowser đạt.
- Lượt backend đầu lỗi một test hook do bản sao thiếu metadata Git. Bổ sung metadata cho bản sao và chạy lại cả suite. Mã dự án và testcase mặc định giữ nguyên.
- Ca QA-01 chạy riêng, dùng router và repository thật với SQLite tạm, danh tính fixture và stub tạo persona. Tái hiện ghi trùng hai dòng assignment_sessions.
