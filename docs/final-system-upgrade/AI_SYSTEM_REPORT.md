# Hệ thống AI

## Đang nối vào runtime

- **Copilot tri thức Advisor.** LangGraph phân tích câu hỏi, lập kế hoạch, tìm dense/BM25 theo metadata và ngày mục tiêu, lựa chọn bằng chứng, sinh và xác minh câu trả lời. Có cache, hạn mức, streaming, fallback và citation. Route nguồn kiểm tra đoạn trích thuộc chính tài liệu mà người dùng mở.
- **Copilot CRM.** Tra cứu và draft dựa trên hội thoại sau kiểm tra ownership. Gợi ý là nội dung để Advisor duyệt; cài đặt đã lưu được tôn trọng khi nạp trang. Khi API tùy chọn lỗi, không tự bật draft bằng mặc định frontend.
- **Roleplay, evaluator và targeted practice.** Runtime thật cho kịch bản nhiều lượt và provider judge, lưu checkpoint và evidence, áp dụng rubric năm tiêu chí và bước duyệt người quản lý. Luyện lại có mục tiêu dùng tiêu chí có bằng chứng của phiên gốc. Voice có đường local và provider tùy cấu hình.
- **Knowledge Base.** Corpus có nguồn, version, ngày hiệu lực và dữ liệu chia đoạn. Kiểm tra index đối chiếu với snapshot. UI hiện chỉ tra cứu và đọc nguồn. Không bật corpus này cho Assistant công khai khi chưa có phân loại và ACL.

## Minh họa hoặc còn thiếu

- `POST /api/v1/chat` nối đồ thị ví dụ trả chuỗi dựa trên input. Đây là route legacy minh họa và không dùng để tính chất lượng Assistant.
- Cổng Customer hiện có hội thoại với Advisor, khai thác xe công khai và workflow đặt lịch. Chưa có chatbot tri thức được phân quyền theo tài liệu công khai hoặc Assistant tài liệu nghiệp vụ riêng cho Manager.
- Chưa có quản trị tài liệu có phiên bản từ UI, đánh giá lại có so sánh lịch sử sau khi duyệt, Training Plan độc lập hoặc chỉnh cấu hình AI động.
- Đợt này không gọi provider ngoài hay thu giọng qua mic thật. Kiểm thử đầu cuối provider, chất lượng factuality, Voice và độ trễ vẫn mở.

## Retrieval đo được

Benchmark `python -m eval.retrieval_eval.run --top-k 10 --reports-dir <thư-mục-tạm>` dùng lại adapter dense/BM25 và RRF hiện hành. Chạy với Chroma và embedding hash cô lập, truy vấn nguyên câu và ngày mục tiêu. Kết quả 35/35 ca đạt, recall@10 trung bình 100%, đúng phiên bản 5/5 ca áp dụng. Có 15 ca dataset không quy định tiêu chí retrieval nên không đưa vào phép đo. Kết quả đo truy hồi đơn lẻ, chưa đo lập kế hoạch, judge, sinh câu trả lời, nguồn nội bộ hoặc embedding cloud. [Lệnh benchmark](../../eval/retrieval_eval/run.py)
