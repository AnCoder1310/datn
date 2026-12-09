# Ranh giới role

Mọi quyết định phân quyền được thực hiện ở **backend**. Frontend chỉ chọn màn hình hiển thị cho từng role.

## 1. Ba vùng role

| Vùng | `UserRole` trong code | Backend | Frontend (route) |
|---|---|---|---|
| ADMIN | `manager`: quản trị toàn hệ thống | `modules/admin/router.py`, `account_router.py`, `practice_review_router.py`, `schedule_router.py`; `/copilot/admin/*` | `/admin` |
| ADMIN (giới hạn) | `showroom_manager`: chỉ các showroom được gán | `modules/admin/showroom_router.py` | `/admin/showroom` |
| ADVISOR | `advisor` | `modules/advisor/router.py`; `/copilot/*`; `/practice/*` | `/advisor` |
| CUSTOMER | `customer` (và khách ẩn danh) | `modules/customer/router.py` | `/customer`; trang đăng nhập/đăng ký `/` |
| SHARED | mọi role đã đăng nhập | `modules/shared/notifications_router.py`, `/auth/session|me|profile|change-password|logout`, `/live/*` | `shared/` |

## 2. Ma trận quyền theo nhóm endpoint

✅ được phép · ⛔ 403 trước mọi validate hoặc truy cập dữ liệu · — không áp dụng.
Khách ẩn danh gọi các endpoint có kiểm tra quyền sẽ nhận 401.

| Nhóm endpoint (`/api/v1…`) | manager | showroom_manager | advisor | customer | Kiểm tra ownership |
|---|---|---|---|---|---|
| `/sales-copilot/manager/*` | ✅ | ⛔ | ⛔ | ⛔ | — |
| `/sales-copilot/manager/advisors/{id}/availability/*` | ✅ | ⛔ | ⛔ | ⛔ | tư vấn viên phải đang hoạt động |
| `/sales-copilot/showroom-manager/*` | ⛔ | ✅ | ⛔ | ⛔ | showroom thuộc phạm vi của quản lý đó |
| `/auth/advisors*`, `/auth/showroom-managers*` | ✅ | ⛔ | ⛔ | ⛔ | — |
| `/manager/*` (duyệt luyện tập, kịch bản, kế hoạch, audit) | ✅ | ⛔ | ⛔ | ⛔ | — |
| `/copilot/admin/*` (kho tri thức) | ✅ | ⛔ | ⛔ | ⛔ | — |
| `/sales-copilot/conversations*`, `/dashboard`, `/calendar`, `/tasks*`, `/appointments/*`, `/preferences`, `/customers/{id}/*`, `/advisor/me/*`, `/seed-demo-data` | ⛔ | ⛔ | ✅ | ⛔ | hội thoại/KH phải thuộc advisor (`owned_conversation`, `IntelligenceStore.authorize`) |
| `/sales-copilot/customers/{id}/transfer` | ✅ | ⛔ | ✅ | ⛔ | advisor chỉ chuyển lead của mình; manager chuyển mọi lead |
| `/copilot/*` (tra cứu, phiên) | ⛔ | ⛔ | ✅ | ⛔ | phiên Copilot thuộc advisor |
| `/practice/*` | ✅ chỉ xem kịch bản | ⛔ | ✅ | ⛔ | phiên luyện tập thuộc advisor |
| `/sales-copilot/customer/me*` | ⛔ | ⛔ | ⛔ | ✅ | ID khách hàng **luôn lấy từ phiên** |
| `/sales-copilot/notifications*` | ✅ | ✅ | ✅ | ✅ | chỉ thông báo của chính người gọi |
| `/sales-copilot/public/*` | ẩn danh | ẩn danh | ẩn danh | ẩn danh | — |

Ma trận này được kiểm tự động bởi `tests/test_architecture/test_rbac_matrix.py`.
Test gọi **mọi** endpoint có bảo vệ (hơn 120 endpoint) bằng từng role không được phép, và yêu cầu kết quả đúng 403.
Các service phía sau là "tripwire", nên nếu handler chạy trước khi kiểm tra quyền thì test sẽ thất bại.
Test cũng gọi ẩn danh và yêu cầu đúng 401.

## 3. Cách kiểm tra quyền được thực hiện

1. **Role**: là dependency gắn ở mức router hoặc decorator, nên chạy **trước** khi validate body.
   - `modules/admin/dependencies.py`: `require_manager_identity`, `require_showroom_manager_identity`.
   - `modules/admin/account_router.py`: `manager_only`.
   - `modules/admin/practice_review_router.py`: `manager_only`.
   - `api/recorded_practice.py`: `staff_only`.
   - `modules/advisor/dependencies.py`: `get_current_user` (chỉ advisor) và `require_transfer_actor`.
   - `modules/customer/dependencies.py`: `require_customer`.
   - `core/permissions.py`: `current_copilot_user`, `knowledge_admin`.
2. **Ownership**: kiểm tra trong module sở hữu dữ liệu, ở dependency hoặc repository. Không bao giờ dựa vào ID do client gửi khi ID đó có thể lấy từ phiên.
3. **Frontend**: `shared/session/RoleGuard.jsx` chỉ quyết định hiển thị:
   - ẩn danh thì chuyển về `/`;
   - sai role thì chuyển về trang chủ của role đó;
   - bắt buộc đổi mật khẩu thì hiện màn đổi mật khẩu.
   - Guard này **không** phải lớp bảo mật.

## 4. Những điểm chưa thuần theo role (đã biết)

- `realtime/api.py` (WebSocket, presence, chat) phục vụ mọi role và vẫn kiểm tra role inline. Logic đúng, nhưng chưa tách theo role.
- `/sales-copilot/customers/{id}/transfer` nằm trong module advisor nhưng manager cũng được gọi. Đây là hành động chung có chủ đích.
- Nhánh `customer` trong `require_conversation_access` và `send_sales_message` không bao giờ chạy, vì `get_current_user` chỉ nhận advisor. Nhánh này được giữ nguyên để không đổi nghiệp vụ.
