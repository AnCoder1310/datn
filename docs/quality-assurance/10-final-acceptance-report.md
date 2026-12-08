# Kết luận kiểm định và điều kiện nghiệm thu

**Chưa đủ điều kiện nghiệm thu toàn bộ bản hiện tại.** Luồng khách, quản lý, phân công, đặt lịch, duyệt/luyện lại và xuất bản tri thức có bằng chứng local. Một lỗi trùng phiên khi bắt đầu bài luyện đã được tái hiện. Quy tắc duyệt tài khoản, chất lượng AI live và production còn phải xác nhận.

## Kết quả đã đo

- Backend mặc định 1.377 đạt, 10 skip, 0 fail. Lượt PostgreSQL/pgvector/Redis bổ sung 5/5 đạt. Sáu skip chưa khép lại là hai ca thiếu dữ liệu fixture và bốn ca riêng Windows.
- Frontend 86/86 ca đạt. ESLint và Vite build đạt.
- Chrome 6/8 nhóm qua toàn bộ. Hai nhóm có bước thất bại do điều hướng Back và test còn nhãn nút cũ. Trong nhóm kiểm mới, nhập–duyệt–phát hành, focus modal và bốn viewport đều qua.
- Gate 3 retriever 35/35 trường hợp có đáp án tìm thấy nguồn top 10, 5/5 ca áp dụng kiểm phiên bản đúng. Đo này dùng chỉ mục Chroma và BM25 thật với embedding hash.
- Ca phát hiện trùng phiên chạy riêng: cùng bài, hai lần 201, hai session_id trong SQLite.

## Trả lời theo yêu cầu kiểm định

1. **Chức năng hiện có.** Đăng nhập và vai trò, tài khoản và phạm vi showroom, CRM và phân công, xe và cổng khách, giữ/đổi/hủy lịch, kho và xuất bản, Copilot, luyện tập và đánh giá, realtime, thông báo, audit và Voice.
2. **Đã xác minh.** Các luồng giao dịch và chính sách chính ở môi trường QA được ghi trong ma trận và E2E. Lịch chống trùng đã chạy trên SQLite và PostgreSQL.
3. **Chưa hoàn thiện hoặc mới có hiện thực.** Duyệt khách mới theo Pending chưa tồn tại trong flow self-signup. Voice có code và test đơn vị, còn thiếu bằng chứng mic và provider. Chưa thấy thao tác rollback kho qua UI.
4. **Ảnh hưởng nghiệp vụ.** Đã tái hiện hai phiên hoạt động từ một bài giao, QA-01. Chính sách khách mới lệch yêu cầu duyệt, QA-02.
5. **Ảnh hưởng dữ liệu và bảo mật.** QA-01 ghi hai liên kết khác nhau vào SQL. DB QA có integrity check ok và FK check không lỗi. Chưa thấy P0 qua các kiểm tra thực hiện, còn phải xác minh bản production và quản lý secret.
6. **AI.** Truy xuất nguồn/ngày có kết quả tốt trong mẫu đã đo, xử lý thiếu căn cứ có ca kịch bản. Chưa đủ dữ liệu mới về chất lượng sinh, độ nhất quán của judge hay nhận dạng giọng nói.
7. **Nâng cấp cần thiết.** Khóa start bài, chốt quy trình tài khoản khách, đo chất lượng Copilot live, điều hướng theo URL, khôi phục bản tri thức và modal nguồn dùng bàn phím.
8. **Trước bảo vệ.** Sửa QA-01. Chốt cách trình bày QA-02. Dùng kết quả đã có cho booking, AI retrieval và ghi rõ phạm vi giả lập. Sửa smoke UI và Back nếu demo phụ thuộc điều hướng này.
9. **Kiểm sau sửa.** Đợt này không sửa code ứng dụng. Đã chạy lại toàn bộ backend sau khi bổ sung metadata Git của bản sao, và chạy riêng các ca hạ tầng từng bị skip. Kiểm tra xác nhận bản vá thực hiện sau khi được duyệt sửa.
10. **Việc còn tồn tại.** Provider và Voice live, HTTPS/CSRF qua reverse proxy, migration/restore production, tải đa worker, phản hồi accessibility toàn bộ, fixture DOCX và kiểm Windows.

## Hồ sơ

- [01 Kiến trúc](01-architecture-audit.md)
- [02 Truy vết chức năng](02-feature-traceability.md)
- [03 Nghiệp vụ](03-business-logic-audit.md)
- [04 UI và UX](04-ui-ux-audit.md)
- [05 AI](05-ai-quality-audit.md)
- [06 API, DB và bảo vệ](06-api-database-security.md)
- [07 E2E và hồi quy](07-e2e-regression-report.md)
- [08 Hiệu năng](08-performance-report.md)
- [09 Lộ trình ưu tiên](09-upgrade-roadmap.md)
