# Audit kiến trúc AI-Sale (trước refactor)

Thời điểm audit: 08/12/2026, trên checkpoint `efe38fd` (nhánh `refactor/role-architecture`).
Phạm vi: `backend/app` (FastAPI) và `frontend/src` (Next.js 16, React 19).

## 1. Hiện trạng tổng quan

| Hạng mục | Hiện trạng |
|---|---|
| Backend | 139 file Python, tổ chức theo **lớp kỹ thuật**: `api/`, `services/`, `integrations/` (repository), `models/`, `agents/`, `knowledge/`, `realtime/`. Không có ranh giới theo role. |
| Frontend | 1 route duy nhất `/`. `app/_components/Workspace.jsx` giữ phiên đăng nhập và rẽ nhánh theo `role` bằng state. Component chia theo tính năng (`copilot`, `roleplay`, `manager`, `public`…), không theo role. |
| Role trong code | 4 giá trị `UserRole`: `manager`, `showroom_manager`, `advisor`, `customer`. Prompt nêu 3 role (ADMIN, ADVISOR, CUSTOMER), nên `showroom_manager` được xếp vào vùng ADMIN, là admin có phạm vi giới hạn theo showroom. |
| Xác thực | Cookie phiên HttpOnly (`p043_session`). `CurrentUserDependency` được gắn vào `app.state.current_user`. Cơ chế này hoạt động tốt nên **giữ nguyên**. |
| Kiểm thử baseline | Backend: 1411 passed, 1 failed (có sẵn từ trước: `test_copilot_streaming::test_stream_logs_dependency_stage_without_private_provider_details`), 10 skipped. Frontend: ESLint sạch, 113 test pass, `next build` OK. |

## 2. Danh mục API theo role (backend)

Tổng 156 path trong OpenAPI. Các file router chính:

| File | Số route | Role phục vụ | Cách kiểm tra quyền |
|---|---|---|---|
| `api/sales_copilot.py` (1825 dòng) | 85 | **cả 4 role** | Kiểm tra inline trong thân handler (`require_manager(user)`, `_require_showroom_manager`, `role_value(user) != …`); một phần dùng dependency (`get_current_user`, `require_customer`, `require_conversation_access`) |
| `api/schedule_admin.py` | 6 | manager | Dependency `manager` |
| `api/auth.py` | 13 | phiên đăng nhập (mọi role) + **quản trị tài khoản (manager)** | Kiểm tra inline `actor.role is not UserRole.MANAGER` |
| `api/recorded_practice.py` | ~45 | advisor (`/practice/*`) + **manager** (`/manager/*`) | Closure `require_role(identity, …)` gọi trong thân handler |
| `api/copilot.py` | 15 | advisor (`/copilot/*`) + manager (`/copilot/admin/*`) | Dependency `current_copilot_user`, `knowledge_admin` |
| `realtime/api.py` | 11 + WebSocket | mọi role | Kiểm tra inline `user.role != …` |
| `api/routes.py`, `api/system.py` | 4 | công khai/hệ thống | không |

Nhóm path trong `api/sales_copilot.py`:

| Path (`/api/v1/sales-copilot…`) | Role |
|---|---|
| `/public/showrooms`, `/public/test-drive` | ẩn danh (khách) |
| `/showroom-manager/*` | showroom_manager |
| `/manager/*` | manager |
| `/advisor/me/showrooms`, `/dashboard`, `/calendar`, `/tasks*`, `/appointments/*`, `/conversations*`, `/preferences`, `/customers/{id}/*`, `/seed-demo-data` | advisor (`get_current_user` chỉ nhận advisor) |
| `/customers/{id}/transfer` | advisor (chủ sở hữu lead) hoặc manager |
| `/customer/me*` | customer |
| `/notifications*`, `/notification-preferences*` | mọi role, giới hạn theo `user_id` |

## 3. Phát hiện

### 3.1 Phân quyền (RBAC)

1. **Kiểm tra role chạy sau validate request.**
   - Với các handler kiểm tra role ngay trong thân hàm, FastAPI validate body trước khi chạy handler. Vì vậy một role sai, gửi body rỗng, nhận **422 kèm mô tả schema** thay vì **403**.
   - Handler không chạy nên không lộ dữ liệu. Tuy vậy, response vẫn lộ cấu trúc payload của endpoint quản trị, và hành vi không nhất quán.
   - Đo bằng ma trận RBAC chạy trên checkpoint: **67 cặp (role, endpoint)** trả 422 thay vì 403. Ví dụ advisor gọi `POST /sales-copilot/manager/customers`; customer gọi `POST /practice/sessions`; mọi role khác manager gọi `PATCH /sales-copilot/showroom-manager/customers/{id}`.
2. **Logic kiểm tra role bị nhân bản.** Có ít nhất 8 biến thể:
   - `require_manager`, `_require_showroom_manager`, `require_customer`;
   - `require_role` của practice, `current_copilot_user`, `knowledge_admin`;
   - `manager` trong schedule_admin, và các kiểm tra inline trong realtime.
   - Thông báo lỗi cũng không thống nhất: có chỗ tiếng Anh, có chỗ tiếng Việt.
3. **Nhánh code không bao giờ chạy.**
   - `require_conversation_access` và `send_sales_message` có nhánh `role == "customer"`.
   - Nhưng cả hai phụ thuộc `get_current_user`, mà dependency này chỉ nhận advisor, nên nhánh customer không bao giờ chạy.
   - Đã giữ nguyên nhánh này, không xóa logic, và ghi nhận ở đây.
4. Quyền sở hữu (ownership) đã được kiểm tra đúng ở repository:
   - `owned_conversation`, `customer_owned_conversation`, `IntelligenceStore.authorize`;
   - Customer Portal lấy ID khách hàng từ phiên;
   - chuyển lead kiểm tra `advisor_id`.
   - Không phát hiện IDOR.

### 3.2 Ranh giới role và trách nhiệm

5. `api/sales_copilot.py` trộn 4 role, 23 schema khai báo inline, các helper nghiệp vụ (`_record_test_drive`, 168 dòng) và câu SQL trực tiếp (`engine.begin()`) ngay trong router.
6. `api/auth.py` trộn phần phiên đăng nhập (dùng chung) với phần quản trị tài khoản tư vấn viên và quản lý showroom (chỉ manager).
7. `api/recorded_practice.py` trộn phần luyện tập của advisor với phần duyệt bài của manager trong cùng một factory.
8. `realtime/api.py` (WebSocket, presence, chat) phục vụ mọi role và kiểm tra role inline.
9. `integrations/sales_copilot_repository.py` (1619 dòng) là repository chung cho mọi role.

### 3.3 Phụ thuộc

10. Backend không có vòng import ở mức module. Đã kiểm tra bằng đồ thị import top-level. Các import kiểu `from pkg import submodule` trong `agents/copilot` không tạo vòng thật.
11. Frontend có import chéo role:
    - `TrainingPlans.jsx` nằm trong `roleplay/` (advisor) nhưng admin dùng. Component tự đoán role qua prop `advisors` và gọi thẳng `managerApi`.
    - `WorkspacePrimitives.jsx` nằm trong `copilot/` (advisor) nhưng 5 màn admin dùng.
    - `api/salesCopilotApi.js` là một client duy nhất gọi endpoint của admin, advisor, customer và public.
    - `practiceApi.getScenarios` được admin dùng.
    - `agendaResource.js` (bus sự kiện, trong `copilot/agenda`) được customer và API client dùng.
12. Frontend chưa có TypeScript. Toàn bộ là JSX/JS; `next build` có bước TypeScript nhưng không có file `.ts`.

## 4. Bảng mapping (Phase 2)

### 4.1 Backend

| File hiện tại | Chức năng | Role | Vị trí mới | Rủi ro |
|---|---|---|---|---|
| `api/sales_copilot.py` (route `/manager/*`) | KH, showroom, hàng chờ phân công, intake, lead-attention | ADMIN (manager) | `modules/admin/router.py` | Trung bình: thứ tự route, tag OpenAPI. Đã kiểm bằng so khớp OpenAPI và 996 probe dispatch |
| `api/sales_copilot.py` (route `/showroom-manager/*`) | KH trong phạm vi showroom | ADMIN (showroom_manager) | `modules/admin/showroom_router.py` | Trung bình, như trên |
| `api/sales_copilot.py` (CRM, agenda, intelligence, transfer, seed) | Không gian tư vấn viên | ADVISOR | `modules/advisor/router.py` | Trung bình, như trên |
| `api/sales_copilot.py` (`/public/*`, `/customer/me*`) | Đặt lịch công khai, Customer Portal | CUSTOMER | `modules/customer/router.py` | Trung bình, như trên |
| `api/sales_copilot.py` (`/notifications*`) | Thông báo theo người dùng | SHARED | `modules/shared/notifications_router.py` | Thấp |
| Schema inline trong `api/sales_copilot.py` | Validate input | theo role dùng | `modules/<role>/schemas.py`, `modules/shared/schemas.py` | Thấp: tên schema OpenAPI giữ nguyên |
| Helper quyền trong `api/sales_copilot.py` | Kiểm tra role/ownership | theo role | `modules/<role>/dependencies.py`, `core/permissions.py` | Cao: test dùng `dependency_overrides` theo đối tượng hàm, nên phải giữ đúng đối tượng và re-export |
| `_record_test_drive`, `_portal_assignment_result` | Nghiệp vụ nhận lead công khai | CUSTOMER | `modules/customer/services.py` | Thấp |
| `assignment_context`, `appointment_conflict` | Dùng bởi cả admin và customer | SHARED | `modules/shared/lead_assignment.py`, `modules/shared/http_errors.py` | Thấp |
| `api/schedule_admin.py` | Ca làm/khóa lịch tư vấn viên | ADMIN | `modules/admin/schedule_router.py` (đường dẫn cũ giữ alias) | Thấp |
| `api/auth.py` (7 route `/auth/advisors*`, `/auth/showroom-managers*`) | Quản trị tài khoản | ADMIN | `modules/admin/account_router.py`, gắn vào router `/auth` ở đúng vị trí cũ | Trung bình: `UpdateProfileRequest` được chuyển sang `models/auth.py` để dùng chung, tên schema giữ nguyên |
| `api/recorded_practice.py` (route `/manager/*`) | Duyệt bài, dashboard, kịch bản, kế hoạch, audit log | ADMIN | `modules/admin/practice_review_router.py` | Trung bình: factory cũ vẫn trả `(practice, manager)` |
| `api/practice_errors.py` | Lỗi chuẩn của Practice | SHARED | `modules/shared/practice_errors.py` (đường dẫn cũ giữ alias) | Thấp |
| `current_copilot_user`, `knowledge_admin` (`api/copilot.py`) | Danh tính advisor/manager | CORE | `core/permissions.py` (re-export từ `api/copilot.py`) | Thấp |
| `services/*`, `integrations/*` | Nghiệp vụ, repository | nhiều role | **Giữ nguyên vị trí** | Cao nếu di chuyển: hơn 300 chuỗi `backend.app.services…`/`integrations…` trong test, kể cả chuỗi `monkeypatch`. Xem REFACTOR_REPORT §4 |
| `agents/*`, `knowledge/*`, `services/evaluator…` | AI: Copilot, Roleplay, RAG, Evaluator | AI | **Giữ nguyên vị trí** (đã là package độc lập) | Như trên |
| `realtime/*` | WebSocket, presence, chat | SHARED/infra | Giữ nguyên | Thấp |

### 4.2 Frontend

| File hiện tại | Chức năng | Role | Vị trí mới | Rủi ro |
|---|---|---|---|---|
| `app/_components/Workspace.jsx` | Phiên + rẽ nhánh role | mọi role | `shared/session/SessionProvider.jsx`, `RoleGuard.jsx`, `NotificationCenter.jsx`, cùng 4 workspace theo role, route `/admin`, `/admin/showroom`, `/advisor`, `/customer` | Cao: đổi URL sau đăng nhập. Đã kiểm bằng trình duyệt |
| `components/manager/*`, `layout/ManagerSidebar.jsx`, `api/managerApi.js` | Quản trị | ADMIN | `modules/admin/{components,layout,api}` | Thấp (codemod) |
| `components/manager/ShowroomWorkspace.jsx` | Quản lý showroom | ADMIN (scoped) | `modules/admin/showroom/` | Thấp |
| `components/copilot`, `roleplay`, `knowledge`, `profile`, `charging`, `layout/Header.jsx`, `public/PublicTestDrivePortal.jsx`, `api/{copilotApi,practiceApi,salesKnowledgeApi}`, `hooks/` (voice/camera), `lib/`, `data/`, `utils/practiceNotices` | Không gian tư vấn viên | ADVISOR | `modules/advisor/…` | Thấp (codemod) |
| `components/public/*` (trừ test-drive desk) | Customer Portal | CUSTOMER | `modules/customer/components/` | Thấp |
| `api/salesCopilotApi.js` | Client chung cho mọi role | tách | `modules/advisor/api/salesCopilotApi.js`, `modules/admin/api/adminSalesApi.js`, `modules/customer/api/customerPortalApi.js`, `shared/api/publicApi.js` | Trung bình: đổi tên đối tượng tại các nơi gọi. Codemod theo tên method |
| `components/roleplay/TrainingPlans.jsx` | Kế hoạch đào tạo | ADMIN + ADVISOR | `shared/components/training/` (nhận API qua prop) | Thấp |
| `components/copilot/customerWorkspace/WorkspacePrimitives.jsx` | Dialog/primitives | ADMIN + ADVISOR | `shared/components/` | Thấp |
| `components/copilot/agenda/agendaResource.js` | Cache + sự kiện thay đổi | mọi role | `shared/hooks/` | Thấp |
| `components/common`, `layout/{AccountMenu,NotificationDrawer}`, `auth`, `api/{client,authApi,liveApi,copilotStream}`, `realtime`, `hooks/{useLoad,useDialogFocus}`, `utils/{scoreFormat,trainingEvidence}` | Dùng chung | SHARED | `shared/…` | Thấp |

Danh sách đầy đủ 155 file đã di chuyển nằm ở [REFACTOR_REPORT.md, phụ lục A](REFACTOR_REPORT.md#phụ-lục-a--danh-sách-file-frontend-đã-di-chuyển).
