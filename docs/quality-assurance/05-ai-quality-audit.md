# Chất lượng AI, RAG và hội thoại

## Truy xuất và xuất bản

Chạy lại Gate 3 với top_k=10, Chroma thật, 359 chunk, embedding hash xác định, BM25 và RRF. Bộ benchmark có 50 mục, 35 mục kèm đáp án truy xuất. **35/35** mục có tài liệu mong đợi trong phạm vi top 10, **5/5** mục có phép chấm phiên bản đạt, **15** mục không có đáp án truy xuất nằm ngoài mẫu số. Runner thực hiện một truy vấn chưa lọc cho mỗi mục. Kết quả thuộc tầng truy xuất. [Runner](../../eval/retrieval_eval/run.py) · [Bộ câu hỏi](../../eval/datasets/copilot_benchmark.json)

Pipeline dùng corpus JSON hoặc văn bản TXT/Markdown đã nhập, parse/chunk theo phần với metadata, embedding, dense và BM25, RRF, chọn ngữ cảnh, sinh đáp án và kiểm chứng. Chrome đã nhập văn bản, duyệt, phát hành và kiểm head mới ready. Bộ test Chroma thật kiểm bảng giá trước/sau ngày hiệu lực, chuẩn hóa model, phạm vi chính sách đặt cọc, citation phiên bản và rollback khi embed hỏng. [Ấn bản tri thức](../../src/knowledge/publication.py) · [Kiểm thử tích hợp](../../tests/test_integrations/test_knowledge_publication.py)

| Tình huống | Kỳ vọng | Kết quả thực tế |
|---|---|---|
| Hỏi thông số một lượt | Trả câu có đoạn và phiên bản | VERIFIED ở đồ thị với Chroma thật và LLM kịch bản. |
| Hỏi bảng giá theo ngày | Bản cũ trước ngày đổi, bản mới từ ngày áp dụng | VERIFIED dense/BM25 với bản QA có mốc rõ. |
| Hỏi trước ngày hiệu lực | Từ chối khi thiếu nguồn | VERIFIED, đồ thị trả abstained và không có citation. |
| Nhiều lượt, hồ sơ khách | Nhận đúng phiên và dữ liệu theo scope | VERIFIED trong suite sessions, context và graph. |
| Mơ hồ, ngoài phạm vi, thiếu căn cứ | Làm rõ, từ chối hoặc trả phần có bằng chứng | VERIFIED graph/contract. Chất lượng live BLOCKED. |
| Timeout, SSE lỗi | Trạng thái lỗi hoặc phục hồi đúng hợp đồng | VERIFIED streaming/agent. Tỷ lệ timeout provider thật BLOCKED. |
| Context dài, câu liên tiếp | Giữ giới hạn, scope và thứ tự phiên | VERIFIED guard/budget trong suite. Tải nhiều người BLOCKED. |
| So sánh, phản đối, gợi ý trả lời | Cùng cơ sở so sánh, gợi ý không tự gửi | Có contract và ca hồi quy. Chrome CRM đã lưu đề xuất có nguồn. Đánh giá câu sinh live BLOCKED. |

## Roleplay, Evaluator và Voice

- Persona, nhu cầu, phản đối, trạng thái lượt gần nhất, transcript, retry và nút kết thúc được chạy với fixture. Chrome đi qua phiên, kết quả, bằng chứng, duyệt và luyện lại. Chưa có phép đo mới của provider thật về nhất quán persona và ghi nhớ nhiều lượt.
- Need Discovery, Product Knowledge, Objection Handling, Policy Accuracy và Closing Next Step có hợp đồng chấm, kiểm evidence và quy tắc điểm tổng. Chrome xác nhận trích đoạn và lý do khi sửa điểm. Chất lượng chấm của model hiện hành cần bộ nhãn độc lập và đo lại.
- Voice capture, runtime và quyền phiên có code/test. Mic thật, nhận dạng vùng miền, WER với transcript chuẩn và độ trễ nói đến phản hồi BLOCKED.
- Ưu tiên bộ câu hỏi live về giá, mẫu xe, điều kiện bảo hành và giới hạn căn cứ trước khi mở rộng model hoặc Voice.
