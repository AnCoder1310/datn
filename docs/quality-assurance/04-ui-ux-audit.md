# Giao diện theo luồng, vai trò và trạng thái

Chrome chạy bản Vite build với FastAPI và SQLite tạm. Các kích thước thực tế trong các kịch bản gồm 1440, 1024, 768 và 390 px. Một số luồng chỉ kiểm tại 1440 và 390. Không đổi giao diện hay sidebar.

## Phát hiện

| Mã | Trang và component | Tái hiện và thực tế | Mong đợi và căn cứ |
|---|---|---|---|
| QA-03, P2, FAILED | Quản lý → Kho tri thức → Showroom. App và điều hướng quản lý. | Mở Kho tri thức, chuyển Showroom, nhấn Back. Ca tự động không quay lại Kho tri thức và rời trang hiện hành. | Back/Forward đi theo màn hình theo quyền. App lưu tab trong React state; ca thực tế xác nhận lịch sử trình duyệt không có entry tương ứng. [App](../../frontend/src/App.jsx) |
| QA-04, P2, FAILED ở test | Tư vấn viên → lối tắt lái thử. Bộ colorWorkflows. | Suite vượt qua đường từ thẻ xe nổi bật đến portal và bảng giá. Cuối suite chờ nút mang tên “Khách đặt lái thử”, timeout. Chuỗi nhãn này không còn trong source. | Sửa contract test theo điểm vào được sản phẩm duyệt. Kiểm lại vùng thao tác cuối. Luồng lái thử chính đã PASS qua customerPortalWorkflows. |
| QA-05, P2, IMPLEMENTED một phần | Xem nguồn Copilot. SourceViewerModal. | Đọc component cho thấy overlay và Escape, chưa thấy role dialog, aria-modal, focus trap/restore như DetailDialog. Kiểm bàn phím trực tiếp với nguồn từ câu trả lời provider thật còn BLOCKED. | Dùng dialog chuẩn, focus vào nội dung, giữ Tab trong modal, trả focus về trích dẫn. [Component](../../frontend/src/components/copilot/SourceViewerModal.jsx) |
| QA-09, P2, VERIFIED về hiển thị | Quản lý → Kho tri thức ở 390 px. ManagerKnowledgeView và DataTable. | Sau khi phát hành, bảng tài liệu chỉ hiện ba cột đầu trong khung nhìn. Bảng bản cập nhật cắt ngang nhãn ngày, nút tiếp trang xuống dòng riêng. Không có tràn ngang toàn trang trong phép đo. | Trên mobile nên ưu tiên tên, hiệu lực và thao tác. Nếu giữ bảng cuộn ngang, cần dấu hiệu cuộn và kiểm truy cập cột thao tác bằng chạm/bàn phím. [Trang kho](../../frontend/src/components/manager/ManagerKnowledgeView.jsx) |

## Phạm vi đã kiểm

- Login, sidebar và header theo vai trò, cổng khách, showroom, tài khoản, kiểm toán, lịch làm việc, lịch hẹn, thông báo, luyện tập, duỵệt nhanh và kho tri thức. Ca Chrome có tạo, sửa, khóa/khôi phục, tìm/lọc, thông báo đọc/chưa đọc và xác nhận kết quả sau ghi.
- Trạng thái rỗng đã đi qua ở showroom/hàng chờ và bảng tìm kiếm. Luồng lịch kiểm 409 và giờ thay thế. Luồng quản trị kiểm lỗi xóa showroom còn tư vấn viên. Luồng luyện kiểm việc yêu cầu lý do sửa điểm. Kho tri thức đã mở modal, kiểm focus/Escape và trả focus về nút mở, nhập tệp TXT, duyệt và phát hành.
- Kiểm tra chiều rộng bằng scrollWidth ở các viewport được ghi trong case. Màu và độ tương phản có kiểm ở một phần suite color trước khi timeout. Chưa có kiểm toàn bộ bàn phím, Safari/Firefox, trình đọc màn hình, mạng suy giảm, form xuất hiện lỗi mạng giữa lúc điều hướng và empty state của mọi bảng. Các nhánh đó là BLOCKED hoặc chưa chạy.
