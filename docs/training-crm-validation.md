# Rà soát và kiểm thử luồng luyện tập và CRM

## Phạm vi

Đã rà soát luồng React/Vite, các API FastAPI, dữ liệu SQLAlchemy, phân quyền theo tài khoản và bộ kiểm thử có sẵn. Baseline ghi nhận 1.259 kiểm thử Python đạt, 7 bỏ qua và 108 kiểm thử JavaScript đạt. ESLint và Vite build đều chạy được. Repo hiện không cấu hình trình kiểm tra kiểu riêng.

## Thay đổi

- **Kết quả luyện tập.** `RoleplayView`, `EvaluationScorecard`, `TrainingTranscript`, `PracticeHistory` và `trainingEvidence` đọc phiên đã lưu, ưu tiên kết quả được duyệt, hiển thị trạng thái do máy chủ cung cấp và kiểm tra mã tin nhắn cùng trích đoạn nguyên văn trước khi điều hướng. Lịch sử trên trang kết quả chỉ hiện phiên cùng tình huống của tư vấn viên.
- **Luyện lại và so sánh.** `targeted_training`, `recorded_practice`, `practice_records`, `practice_persistence` và `practiceApi` thêm `POST /api/v1/practice/{session_id}/targeted`. API chi tiết lượt luyện trả thêm đề xuất, kỹ năng đã luyện lại và kết quả so sánh khi có. Bảng bổ sung `practice_training_focus` lưu phiên gốc, tiêu chí và mốc so sánh. Các bảng cũ giữ nguyên cấu trúc. SQLAlchemy tạo bảng theo cơ chế khởi tạo sẵn có của dự án. Checkpoint khởi tạo theo kiểu chỉ chèn một lần để yêu cầu lặp không ghi đè tiến độ.
- **Dashboard tư vấn viên.** `DashboardView`, `CopilotWorkspace` và `sales_agenda_service` bổ sung danh sách lịch hẹn hôm nay và sắp tới cho API Dashboard, giữ banner xe, dải chỉ số và hai cột theo bố cục trước đợt sửa. Tiến độ từ API luyện tập và lịch hẹn hôm nay nằm trong mục mở rộng cuối Dashboard. Lịch hẹn dùng giờ Việt Nam, chỉ lấy mục đang hoạt động thuộc tư vấn viên. Banner và ảnh trang chủ giữ nguyên theo hiện trạng của repo.
- **Hồ sơ 360°.** `appointment_intent`, `intelligence_engine`, `customer_intelligence_store`, `AppointmentRecommendations` và `TaskEditor` dùng luồng phân tích và duyệt đề xuất hiện có. Chỉ đưa giờ, địa điểm, dòng xe vào đề xuất khi có căn cứ từ tin của khách. Loại “Gọi tư vấn” tiếp tục dùng loại công việc gọi lại của lịch hiện tại. Đề xuất đổi hoặc hủy phải có lịch đích. Luồng duyệt đối chiếu nguồn, quyền sở hữu, trạng thái và trùng giờ. Sau khi lưu, thông báo thay đổi nội bộ cập nhật Hồ sơ 360°, Dashboard và Lịch. Phiên bản trích xuất được tăng lên để lần phân tích tiếp theo rà lại tin cũ. Lịch tự tạo thủ công và công cụ tạo việc theo tin nhắn vẫn có luồng riêng.
- **Training Review.** `ManagerReviewModal` và `ManagerReviewView` bổ sung bản tóm tắt, đánh dấu đúng câu trích dẫn, chế độ xem theo tab trên màn hình nhỏ và tải lại trạng thái đã duyệt khi nhận lỗi lúc gửi quyết định. Điểm AI gốc, điểm đã duyệt, nhận xét và lý do chỉnh điểm dùng quy trình lưu sẵn có. Hệ thống hiện hỗ trợ duyệt, chỉnh điểm có lý do và chuyển bài.
- Không xóa tệp hay dữ liệu. Trình chấm vẫn dùng rubric đầy đủ và thang điểm 1–3. Cờ đạt được hiển thị theo giá trị đã lưu. Trình chấm hiện trả giá trị trống cho cờ này.

## Ca kiểm thử đã chạy

Các ca API và lưu trữ dùng SQLite riêng cho từng bài. Kiểm thử trình duyệt chạy giao diện thực với phản hồi API mô phỏng để xem được đúng các trạng thái.

### TR-01 · Training Result · Bằng chứng và kết quả

- Điều kiện và dữ liệu. Có phiên đã chấm với một mã tin và trích dẫn hợp lệ, một câu trích không có trong tin và một tin khác của khách.
- Thao tác. Đổi thứ tự tin trong kiểm thử đơn vị. Mở kết quả rồi nhấn trích dẫn ở 1.440 px và 390 px trong Chromium.
- Kỳ vọng. Điểm và trạng thái hiển thị từ kết quả. Chỉ trích dẫn đúng khớp mới mở và tô sáng phần nguyên văn.
- Thực tế. Đạt cả kiểm thử đơn vị và trình duyệt. Kiểm thử API hiện có cũng chặn truy cập phiên của tư vấn viên khác. Xem `trainingEvidence.test.mjs`, `test_recorded_practice.py` và `trainingWorkflows.cjs`.

### TT-01 · Targeted Training · Tạo lại đúng phiên và kỹ năng

- Điều kiện và dữ liệu. Chủ phiên có một tiêu chí 1/3 với câu trích nguyên văn và gợi ý hành động. Hai yêu cầu dùng cùng mã.
- Thao tác. Gửi yêu cầu trước và sau khi hoàn tất đánh giá, thử bằng tài khoản khác và quản lý, sau đó gửi hai lần và mở phòng luyện bằng Chromium.
- Kỳ vọng. Phiên chưa chấm hoặc sai quyền bị từ chối. Hai yêu cầu hợp lệ trả cùng mã phiên mới, cùng tình huống và lưu kỹ năng mục tiêu.
- Thực tế. Đạt. Mục tiêu được hiển thị tại 390 px. Kiểm thử checkpoint chạy với hai đối tượng lưu trữ và xác nhận khởi tạo lại giữ nguyên lượt đã có. Xem `test_recorded_practice.py`, `test_practice_persistence.py` và `trainingWorkflows.cjs`.

### TT-02 · Comparison · Điều kiện tính chênh lệch

- Điều kiện và dữ liệu. Lượt luyện lại có mốc 1/3 và kết quả mới 3/3.
- Thao tác. Đọc chi tiết lượt mới, bỏ transcript, sau đó đổi phiên bản rubric trên bài kiểm thử.
- Kỳ vọng. Cặp đủ dữ liệu tăng 2 điểm. Với nguồn bị thiếu hoặc rubric khác, chênh lệch để trống và có lý do.
- Thực tế. Đạt ở mức API. Xem `test_recorded_practice.py`.

### DB-01 · Advisor Dashboard · Múi giờ, trạng thái và quyền

- Điều kiện và dữ liệu. Lịch trước và sau 00:00 Việt Nam, lịch đã hủy, lịch đã hoàn thành, công việc cá nhân và lịch của người khác.
- Thao tác. Đọc Dashboard lúc 23:55 giờ Việt Nam. Mở Dashboard Chromium để kiểm tra thứ tự banner, chỉ số, hàng đợi và nhiệm vụ ở hai kích thước màn hình. Mở mục bổ sung để xem lịch hôm nay và vào trang luyện tập.
- Kỳ vọng. Lịch của hai ngày nằm đúng mục. Các lịch không thuộc phạm vi được lọc. Banner và dải chỉ số hiện trước các cột hàng đợi và nhiệm vụ. Các mục bổ sung chỉ mở khi người dùng chọn.
- Thực tế. Đạt. Kiểm thử dữ liệu xác nhận số truy vấn đọc bị giới hạn và Dashboard không tạo hội thoại. Xem `test_agenda.py` và `trainingWorkflows.cjs`.

### C360-01 · Hồ sơ 360° · Ý định, điền sẵn và xác nhận

- Điều kiện và dữ liệu. Một câu hỏi lái thử chung và một yêu cầu rõ có xe và địa điểm nhưng thiếu giờ. Có thêm ca gọi tư vấn nêu rõ “chiều mai 3 giờ” và ca giờ mơ hồ.
- Thao tác. Chạy phân tích với bộ trích xuất mô phỏng. Mở biểu mẫu trong Chromium và kiểm tra trường ngày giờ. Thử duyệt bằng sai tài khoản, thiếu giờ và hai lần cùng nội dung. Đọc lại Dashboard và Lịch.
- Kỳ vọng. Chỉ ý định rõ tạo đề xuất. Giờ hoặc địa điểm thiếu căn cứ để trống. Thao tác sai quyền và dữ liệu thiếu bị từ chối. Duyệt lặp tạo đúng một lịch gắn với tin nguồn và hội thoại.
- Thực tế. Đạt ở các lớp đơn vị, SQL và trình duyệt. Xem `test_appointment_intent.py`, `test_intelligence_v2.py` và `trainingWorkflows.cjs`.

### RV-01 · Training Review · Bằng chứng và lưu quyết định

- Điều kiện và dữ liệu. Có bản chấm AI hoàn chỉnh, một tiêu chí đã chấm và một câu trích hợp lệ.
- Thao tác. Mở bài bằng quản lý trên Chromium 390 px, nhấn bằng chứng, đổi điểm và gửi với lý do trống rồi bổ sung lý do. Kiểm tra API bằng tư vấn viên. Gửi hai quyết định đồng thời từ hai đối tượng lưu trữ.
- Kỳ vọng. Điều hướng đúng tin và tô sáng câu. Bắt buộc lý do khi sửa điểm. Tài khoản không có vai trò quản lý bị từ chối. Chỉ lưu một quyết định và giữ bản chấm AI.
- Thực tế. Đạt. Xem `test_recorded_practice.py`, `test_practice_records.py` và `trainingWorkflows.cjs`.

## Giới hạn nghiệm thu

- Kiểm thử UI dùng dữ liệu mô phỏng. Các ca lưu trữ và phân quyền backend chạy riêng bằng dữ liệu kiểm thử thật trong SQLite. Chưa chạy một lượt từ trình duyệt qua cơ sở dữ liệu triển khai và nhà cung cấp AI hoặc gọi thoại trực tiếp.
- Chưa xác nhận tạo bảng mới trên PostgreSQL triển khai. Kiểm thử tự tạo bảng và đọc dữ liệu cũ được thực hiện trên SQLite. Chưa chạy trình kiểm tra kiểu riêng vì repo chưa cấu hình.
- Luồng lịch nội bộ đang dùng cơ chế làm mới giao diện có sẵn. Chưa có phát thông báo riêng cho đề xuất lịch qua kênh ngoài. Luồng duyệt bài hiện có chưa có quyết định từ chối và lưu lý do từ chối.
- Tiếp tục kiểm tra cách trích xuất thời gian theo tiếng Việt với dữ liệu thực. Các biểu đạt không đối chiếu được với tin nguồn cần tư vấn viên điền hoặc xác nhận.

## Kết quả chạy cuối

- Python. 1.273 ca được thu thập, 1.266 đạt, 0 thất bại, 7 bỏ qua. Các ca bỏ qua gồm 1 ca cần cơ sở dữ liệu pgvector thử nghiệm, 2 ca cần fixture Word và 4 ca chỉ dành cho Windows.
- JavaScript. 109 đạt, 0 thất bại, 0 bỏ qua.
- Chromium. Đạt các luồng kết quả, luyện lại, Dashboard, đề xuất lịch và duyệt bài. Có kiểm tra ở màn hình 1.440 px và 390 px.
- ESLint, Ruff trên các tệp Python thay đổi và kiểm tra khoảng trắng Git đều đạt. Vite build đạt và vẫn cảnh báo về kích thước gói JavaScript.

Chạy lại backend với `.venv/bin/python -m pytest tests -q -rs`. Trong thư mục `frontend`, chạy `npm run lint`, `npm run build` và `node --test tests/*.test.mjs src/components/roleplay/PracticeRoom.test.js src/utils/practiceNotices.test.js`.

Kiểm thử trình duyệt cần Playwright và Chromium cài sẵn. Chạy `node frontend/tests/browser/trainingWorkflows.cjs` khi frontend đang chạy với Co-pilot hiện hành. Có thể đặt `TEST_BASE_URL` nếu chạy trên cổng khác, `PLAYWRIGHT_MODULE` nếu Playwright nằm ngoài dự án và `PLAYWRIGHT_CHROMIUM` nếu dùng tệp Chromium riêng.
