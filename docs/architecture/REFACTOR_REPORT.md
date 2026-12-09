# Báo cáo refactor kiến trúc theo role

Nhánh: `refactor/role-architecture` · Checkpoint để rollback: commit `efe38fd` · Ngày: 08/12/2026

## 1. Đã làm

### Backend
- **Tách `api/sales_copilot.py`** (1825 dòng, 85 route, 4 role) thành các module theo role:
  - `modules/admin/{router,showroom_router}.py`;
  - `modules/advisor/router.py`;
  - `modules/customer/router.py`;
  - `modules/shared/notifications_router.py`.
  - Mỗi module có `schemas.py`, `dependencies.py` và `services.py` riêng.
  - Việc tách được thực hiện bằng script AST, không gõ lại code bằng tay. `api/sales_copilot.py` nay chỉ còn 102 dòng, làm nhiệm vụ ghép router và re-export tên cũ.
- **Đưa phần quản trị ra khỏi router dùng chung:**
  - 7 route quản trị tài khoản chuyển từ `api/auth.py` sang `modules/admin/account_router.py`;
  - 25 route duyệt luyện tập chuyển từ `api/recorded_practice.py` sang `modules/admin/practice_review_router.py`;
  - `schedule_admin` chuyển vào `modules/admin`.
  - Đường dẫn file cũ vẫn import được nhờ alias.
- **Gom phân quyền về một chỗ và kiểm tra trước khi validate:**
  - `core/permissions.py` chứa danh tính advisor/manager.
  - Mỗi vùng role có guard ở mức router hoặc decorator.
  - Kết quả: role sai nhận **403 trước khi validate body**. Trước đây có 67 cặp (role, endpoint) trả 422 kèm mô tả schema.
- **Không đổi hợp đồng API:**
  - OpenAPI của toàn bộ ứng dụng (156 path) giống hệt checkpoint, gồm schema, operationId và tag.
  - 996 request probe vào router sales-copilot được dispatch tới đúng handler như trước.
  - Không đổi database, JWT/cookie, hay nghiệp vụ.

### Frontend
- **Route theo role:**
  - `/` dùng để đăng nhập;
  - `/admin` cho manager, `/admin/showroom` cho showroom_manager;
  - `/advisor` cho advisor, `/customer` cho customer.
  - Mỗi vùng được bọc `RoleGuard`.
  - `Workspace.jsx` (450 dòng) được tách thành `shared/session/SessionProvider` (phiên, live, thông báo), `NotificationCenter` và 4 workspace theo role.
- **155 file được chuyển** sang `modules/{admin,advisor,customer}` và `shared/` bằng codemod. Codemod resolve từng import theo cây file cũ rồi ghi lại đường dẫn mới.
- **Gỡ toàn bộ import chéo role:**
  - `salesCopilotApi` được tách thành `adminSalesApi`, `customerPortalApi`, `publicApi` và `salesCopilotApi` (advisor).
  - Thêm `scenarioApi` dùng chung.
  - `TrainingPlans` nhận API qua prop thay vì tự đoán role.
  - `WorkspacePrimitives` và `agendaResource` chuyển vào `shared`.
- **Không redesign:** markup và CSS của các màn giữ nguyên. Chỉ đổi đường dẫn import, cách nối phiên và URL.

### Tài liệu
- `AUDIT_ARCHITECTURE.md`: audit và bảng mapping.
- `NEW_PROJECT_STRUCTURE.md`, `ROLE_BOUNDARIES.md`, `DEPENDENCY_RULES.md` và báo cáo này.

## 2. Kiểm thử đã chạy

| Kiểm thử | Kết quả |
|---|---|
| Backend pytest toàn bộ | **1422 passed, 1 failed, 10 skipped**. Lỗi duy nhất là `test_copilot_streaming::test_stream_logs_dependency_stage_without_private_provider_details`, đã lỗi y hệt ở baseline (1411 passed, 1 failed) |
| Test kiến trúc backend mới (`tests/test_architecture`) | 11/11 pass: 8 test quy tắc phụ thuộc/vòng import, 3 test ma trận RBAC |
| Ma trận RBAC chạy ngược trên checkpoint (kiểm chứng test có tác dụng) | Thất bại như mong đợi: ≥ 67 cặp trả 422 thay vì 403 |
| So khớp OpenAPI toàn ứng dụng với checkpoint | Giống hệt |
| Probe dispatch router sales-copilot (996 request) | Giống hệt |
| `ruff check` (F, I, E9) trên `backend/app` | Sạch |
| Frontend ESLint | Sạch |
| Frontend unit test (`npm test`) | **135/135 pass**. Baseline là 113; thêm `architecture.test.mjs` (5), `roleRouting.test.mjs` (4) và `practiceNotices.test.js` (13). File cuối có từ trước nhưng chưa nằm trong script test |
| `next build` (server) và `AI_SALE_STATIC_EXPORT=1 next build` (Docker) | Cả hai OK, có 4 route role |
| Trình duyệt (Playwright, API thật) | Xem chi tiết bên dưới bảng |
| Đi lại toàn bộ Customer Portal (desktop + mobile 390px) | 11/11 bước OK, không lỗi console, không tràn ngang |

Chi tiết kiểm thử trên trình duyệt:

- **Ẩn danh**: cả 4 vùng đều chuyển về trang đăng nhập.
- **Manager**:
  - Đăng nhập thì vào `/admin`.
  - Mở `/advisor`, `/customer` hoặc `/admin/showroom` đều bị chuyển về `/admin`.
  - API của advisor, customer và showroom-manager trả 403.
  - API admin trả 200.
- **Customer**:
  - Đăng ký thì vào `/customer`, duyệt được portal.
  - Mở `/admin` hoặc `/advisor` đều bị chuyển về `/customer`.
  - API staff trả 403; portal trả 200.
  - Đăng xuất thì về `/`.
- **Advisor**: chưa chạy được trên trình duyệt, xem mục 3.
- Không có lỗi console.

## 3. Chưa hoàn thành hoặc cần người dùng xác nhận

1. **Luồng advisor trên trình duyệt chưa chạy được.**
   - Mật khẩu `DEMO_ADVISOR_PASSWORD` trong `.env` không khớp tài khoản `advisor.demo` trong DB local (đăng nhập trả 401).
   - Tôi không tự tạo tài khoản nhân viên mới.
   - Phần advisor hiện được kiểm bằng:
     - test render `AdvisorWorkspace` trong phiên giả lập;
     - test RBAC backend;
     - toàn bộ test component advisor có sẵn.
   - Cần một tài khoản advisor hợp lệ để chạy `e2e_roles.cjs` đủ cả 4 role.
2. **Chưa có test e2e trên trình duyệt cho showroom_manager.** Lý do tương tự: không có tài khoản. Phần này mới được kiểm bằng test RBAC và test render.
3. **Chưa chuyển sang TypeScript.** Frontend vẫn là JSX/JS. Việc chuyển dần (`allowJs`) chưa được bắt đầu.

## 4. Những phần cố ý giữ nguyên (và lý do)

| Hạng mục | Lý do |
|---|---|
| `services/`, `integrations/` (repository), `models/` vẫn tổ chức theo lớp kỹ thuật, chưa chuyển vào từng `modules/<role>` | Hơn 300 tham chiếu `backend.app.services…`/`integrations…` trong test, nhiều chỗ là chuỗi `monkeypatch`. `sales_copilot_repository.py` (1619 dòng) phục vụ mọi role. Tách file này cần thiết kế lại repository, vượt phạm vi "không sửa business logic không liên quan". Bước tiếp theo nên tách repository này theo aggregate (customer, appointment, showroom, conversation) |
| `agents/`, `knowledge/`, `services/evaluator…` chưa gom vào thư mục `ai/` | Các package này đã độc lập với role và không import router. Đổi tên chỉ làm khác đi, không đem lại lợi ích thực, mà phải sửa hơn 150 đường dẫn trong test |
| Truy cập DB trực tiếp trong router mới | Code được chuyển nguyên vẹn để giữ hành vi. Test `KNOWN_DEBT` khóa danh sách hiện tại, nên chỉ được giảm, không được tăng |
| `realtime/api.py` (WebSocket) | Kiểm tra role inline nhưng đúng. Đây là hạ tầng dùng chung |
| Next.js Proxy (middleware) | Bản Docker dùng static export, mà static export không hỗ trợ Proxy. Phân quyền thật nằm ở backend; frontend dùng `RoleGuard` phía client, chạy được ở cả hai chế độ build |
| Nhánh `customer` trong `require_conversation_access` và `send_sales_message` | Nhánh này không bao giờ chạy (chỉ advisor tới được), nhưng được giữ để không đổi nghiệp vụ |

## 5. Thay đổi hành vi người dùng có thể thấy

- Sau khi đăng nhập, URL đổi từ `/` sang `/admin`, `/admin/showroom`, `/advisor` hoặc `/customer`. Có thể đánh dấu trang hoặc mở lại trực tiếp các URL này.
- Role sai gọi API quản trị nay nhận **403**, không còn 422. Thông báo 403 của 7 endpoint quản trị tài khoản được thống nhất thành "Chỉ quản trị viên được thực hiện thao tác này."

## 6. Rollback

`git checkout efe38fd`. Lần refactor này không có migration dữ liệu, nên không cần làm thêm bước nào khác.

## Phụ lục A – Danh sách file frontend đã di chuyển

> Cập nhật (BUG-10): 8 file trong bảng dưới đây đã bị xóa sau khi xác minh không còn import tĩnh/động, test, script hay tham chiếu backend nào: `ChargingView.jsx`, `VinFastShowcaseHero.jsx`, `realUploadedDocs.js`, `requiredDocsData.js`, `scenarioData.js`, `stationData.js`, `EmptyState.jsx`, `Skeleton.jsx`. Giữ lại `salesKnowledgeApi.js`, `usePushToTalk.js`, `PracticeRoomVoice.css` vì test còn đọc trực tiếp.

| Vị trí cũ | Vị trí mới |
|---|---|
| `src/api/authApi.js` | `src/shared/api/authApi.js` |
| `src/api/client.js` | `src/shared/api/client.js` |
| `src/api/copilotApi.js` | `src/modules/advisor/api/copilotApi.js` |
| `src/api/copilotStream.js` | `src/shared/api/copilotStream.js` |
| `src/api/liveApi.js` | `src/shared/api/liveApi.js` |
| `src/api/managerApi.js` | `src/modules/admin/api/managerApi.js` |
| `src/api/practiceApi.js` | `src/modules/advisor/api/practiceApi.js` |
| `src/api/salesCopilotApi.js` | `src/modules/advisor/api/salesCopilotApi.js` |
| `src/api/salesKnowledgeApi.js` | `src/modules/advisor/api/salesKnowledgeApi.js` |
| `src/components/auth/ChangePasswordView.jsx` | `src/shared/components/auth/ChangePasswordView.jsx` |
| `src/components/auth/LoginView.jsx` | `src/shared/components/auth/LoginView.jsx` |
| `src/components/auth/loginView.css` | `src/shared/components/auth/loginView.css` |
| `src/components/charging/ChargingView.jsx` | `src/modules/advisor/components/charging/ChargingView.jsx` |
| `src/components/common/AdminDialog.jsx` | `src/shared/components/common/AdminDialog.jsx` |
| `src/components/common/Badge.jsx` | `src/shared/components/common/Badge.jsx` |
| `src/components/common/Button.jsx` | `src/shared/components/common/Button.jsx` |
| `src/components/common/CopilotLogo.jsx` | `src/shared/components/common/CopilotLogo.jsx` |
| `src/components/common/DataTable.jsx` | `src/shared/components/common/DataTable.jsx` |
| `src/components/common/EmptyState.jsx` | `src/shared/components/common/EmptyState.jsx` |
| `src/components/common/ErrorState.jsx` | `src/shared/components/common/ErrorState.jsx` |
| `src/components/common/Icons.jsx` | `src/shared/components/common/Icons.jsx` |
| `src/components/common/Modal.jsx` | `src/shared/components/common/Modal.jsx` |
| `src/components/common/NoticeDialog.css` | `src/shared/components/common/NoticeDialog.css` |
| `src/components/common/NoticeDialog.jsx` | `src/shared/components/common/NoticeDialog.jsx` |
| `src/components/common/Skeleton.jsx` | `src/shared/components/common/Skeleton.jsx` |
| `src/components/common/dataTable.css` | `src/shared/components/common/dataTable.css` |
| `src/components/common/dataTableModel.js` | `src/shared/components/common/dataTableModel.js` |
| `src/components/common/tablePreferences.js` | `src/shared/components/common/tablePreferences.js` |
| `src/components/common/useTableQuery.js` | `src/shared/components/common/useTableQuery.js` |
| `src/components/copilot/CopilotView.jsx` | `src/modules/advisor/components/copilot/CopilotView.jsx` |
| `src/components/copilot/CustomerSalesCopilotView.jsx` | `src/modules/advisor/components/copilot/CustomerSalesCopilotView.jsx` |
| `src/components/copilot/ProductContextPanel.jsx` | `src/modules/advisor/components/copilot/ProductContextPanel.jsx` |
| `src/components/copilot/SourceViewerModal.jsx` | `src/modules/advisor/components/copilot/SourceViewerModal.jsx` |
| `src/components/copilot/agenda/CalendarView.jsx` | `src/modules/advisor/components/copilot/agenda/CalendarView.jsx` |
| `src/components/copilot/agenda/CopilotWorkspace.jsx` | `src/modules/advisor/components/copilot/agenda/CopilotWorkspace.jsx` |
| `src/components/copilot/agenda/DashboardView.jsx` | `src/modules/advisor/components/copilot/agenda/DashboardView.jsx` |
| `src/components/copilot/agenda/VinFastShowcaseHero.jsx` | `src/modules/advisor/components/copilot/agenda/VinFastShowcaseHero.jsx` |
| `src/components/copilot/agenda/agenda.css` | `src/modules/advisor/components/copilot/agenda/agenda.css` |
| `src/components/copilot/agenda/agendaData.js` | `src/modules/advisor/components/copilot/agenda/agendaData.js` |
| `src/components/copilot/agenda/agendaResource.js` | `src/shared/hooks/agendaResource.js` |
| `src/components/copilot/citationGroups.js` | `src/modules/advisor/components/copilot/citationGroups.js` |
| `src/components/copilot/customerWorkspace/AppointmentRecommendations.jsx` | `src/modules/advisor/components/copilot/customerWorkspace/AppointmentRecommendations.jsx` |
| `src/components/copilot/customerWorkspace/ConversationIntelligence.jsx` | `src/modules/advisor/components/copilot/customerWorkspace/ConversationIntelligence.jsx` |
| `src/components/copilot/customerWorkspace/ConversationWorkspace.jsx` | `src/modules/advisor/components/copilot/customerWorkspace/ConversationWorkspace.jsx` |
| `src/components/copilot/customerWorkspace/CreateTaskDialog.jsx` | `src/modules/advisor/components/copilot/customerWorkspace/CreateTaskDialog.jsx` |
| `src/components/copilot/customerWorkspace/CustomerHistory.jsx` | `src/modules/advisor/components/copilot/customerWorkspace/CustomerHistory.jsx` |
| `src/components/copilot/customerWorkspace/CustomerIntelligenceRail.jsx` | `src/modules/advisor/components/copilot/customerWorkspace/CustomerIntelligenceRail.jsx` |
| `src/components/copilot/customerWorkspace/CustomerKnowledgeTool.jsx` | `src/modules/advisor/components/copilot/customerWorkspace/CustomerKnowledgeTool.jsx` |
| `src/components/copilot/customerWorkspace/CustomerList.jsx` | `src/modules/advisor/components/copilot/customerWorkspace/CustomerList.jsx` |
| `src/components/copilot/customerWorkspace/CustomerProfile.jsx` | `src/modules/advisor/components/copilot/customerWorkspace/CustomerProfile.jsx` |
| `src/components/copilot/customerWorkspace/CustomerToolsDrawer.jsx` | `src/modules/advisor/components/copilot/customerWorkspace/CustomerToolsDrawer.jsx` |
| `src/components/copilot/customerWorkspace/WorkspacePrimitives.jsx` | `src/shared/components/WorkspacePrimitives.jsx` |
| `src/components/copilot/customerWorkspace/customerIntelligence.js` | `src/modules/advisor/components/copilot/customerWorkspace/customerIntelligence.js` |
| `src/components/copilot/customerWorkspace/customerLookupStore.js` | `src/modules/advisor/components/copilot/customerWorkspace/customerLookupStore.js` |
| `src/components/copilot/customerWorkspace/customerWorkspace.css` | `src/modules/advisor/components/copilot/customerWorkspace/customerWorkspace.css` |
| `src/components/copilot/customerWorkspace/lookupHistory.js` | `src/modules/advisor/components/copilot/customerWorkspace/lookupHistory.js` |
| `src/components/copilot/customerWorkspace/useCustomerWorkspace.js` | `src/modules/advisor/components/copilot/customerWorkspace/useCustomerWorkspace.js` |
| `src/components/copilot/customerWorkspace/useSalesLookup.js` | `src/modules/advisor/components/copilot/customerWorkspace/useSalesLookup.js` |
| `src/components/copilot/customerWorkspace/workspaceData.js` | `src/modules/advisor/components/copilot/customerWorkspace/workspaceData.js` |
| `src/components/copilot/customerWorkspace/workspaceFeatures.js` | `src/modules/advisor/components/copilot/customerWorkspace/workspaceFeatures.js` |
| `src/components/copilot/customerWorkspace/workspaceStorage.js` | `src/modules/advisor/components/copilot/customerWorkspace/workspaceStorage.js` |
| `src/components/copilot/markdownRenderer.jsx` | `src/modules/advisor/components/copilot/markdownRenderer.jsx` |
| `src/components/knowledge/KnowledgeView.jsx` | `src/modules/advisor/components/knowledge/KnowledgeView.jsx` |
| `src/components/knowledge/knowledge.css` | `src/modules/advisor/components/knowledge/knowledge.css` |
| `src/components/knowledge/sourceReference.js` | `src/modules/advisor/components/knowledge/sourceReference.js` |
| `src/components/layout/AccountMenu.jsx` | `src/shared/components/layout/AccountMenu.jsx` |
| `src/components/layout/Header.jsx` | `src/modules/advisor/layout/Header.jsx` |
| `src/components/layout/ManagerSidebar.jsx` | `src/modules/admin/layout/ManagerSidebar.jsx` |
| `src/components/layout/NotificationDrawer.jsx` | `src/shared/components/layout/NotificationDrawer.jsx` |
| `src/components/layout/accountMenu.css` | `src/shared/components/layout/accountMenu.css` |
| `src/components/layout/managerShell.css` | `src/modules/admin/layout/managerShell.css` |
| `src/components/manager/AdvisorDrawer.jsx` | `src/modules/admin/components/AdvisorDrawer.jsx` |
| `src/components/manager/KnowledgePublication.jsx` | `src/modules/admin/components/KnowledgePublication.jsx` |
| `src/components/manager/ManagerAccountsView.jsx` | `src/modules/admin/components/ManagerAccountsView.jsx` |
| `src/components/manager/ManagerAdvisorSchedule.jsx` | `src/modules/admin/components/ManagerAdvisorSchedule.jsx` |
| `src/components/manager/ManagerAssignmentsView.jsx` | `src/modules/admin/components/ManagerAssignmentsView.jsx` |
| `src/components/manager/ManagerAuditView.jsx` | `src/modules/admin/components/ManagerAuditView.jsx` |
| `src/components/manager/ManagerCustomerTransferDialog.jsx` | `src/modules/admin/components/ManagerCustomerTransferDialog.jsx` |
| `src/components/manager/ManagerDashboard.jsx` | `src/modules/admin/components/ManagerDashboard.jsx` |
| `src/components/manager/ManagerKnowledgeView.jsx` | `src/modules/admin/components/ManagerKnowledgeView.jsx` |
| `src/components/manager/ManagerPageHeading.jsx` | `src/modules/admin/components/ManagerPageHeading.jsx` |
| `src/components/manager/ManagerReviewModal.jsx` | `src/modules/admin/components/ManagerReviewModal.jsx` |
| `src/components/manager/ManagerReviewView.jsx` | `src/modules/admin/components/ManagerReviewView.jsx` |
| `src/components/manager/ManagerScenariosView.jsx` | `src/modules/admin/components/ManagerScenariosView.jsx` |
| `src/components/manager/ManagerShowroomsView.jsx` | `src/modules/admin/components/ManagerShowroomsView.jsx` |
| `src/components/manager/ShowroomManagerAccounts.jsx` | `src/modules/admin/components/ShowroomManagerAccounts.jsx` |
| `src/components/manager/ShowroomWorkspace.jsx` | `src/modules/admin/showroom/ShowroomWorkspace.jsx` |
| `src/components/manager/knowledgeDocumentTypes.js` | `src/modules/admin/components/knowledgeDocumentTypes.js` |
| `src/components/manager/knowledgePublication.css` | `src/modules/admin/components/knowledgePublication.css` |
| `src/components/manager/managerContent.css` | `src/modules/admin/components/managerContent.css` |
| `src/components/manager/managerDashboard.css` | `src/modules/admin/components/managerDashboard.css` |
| `src/components/manager/managerShowrooms.css` | `src/modules/admin/components/managerShowrooms.css` |
| `src/components/manager/reviewPanel.css` | `src/modules/admin/components/reviewPanel.css` |
| `src/components/profile/ProfileView.jsx` | `src/modules/advisor/components/profile/ProfileView.jsx` |
| `src/components/profile/profile.css` | `src/modules/advisor/components/profile/profile.css` |
| `src/components/public/CustomerBooking.jsx` | `src/modules/customer/components/CustomerBooking.jsx` |
| `src/components/public/CustomerHome.jsx` | `src/modules/customer/components/CustomerHome.jsx` |
| `src/components/public/CustomerPortalChat.jsx` | `src/modules/customer/components/CustomerPortalChat.jsx` |
| `src/components/public/CustomerPortalViews.jsx` | `src/modules/customer/components/CustomerPortalViews.jsx` |
| `src/components/public/CustomerShowrooms.jsx` | `src/modules/customer/components/CustomerShowrooms.jsx` |
| `src/components/public/CustomerVehicleCatalog.jsx` | `src/modules/customer/components/CustomerVehicleCatalog.jsx` |
| `src/components/public/PortalChrome.jsx` | `src/modules/customer/components/PortalChrome.jsx` |
| `src/components/public/PublicTestDrivePortal.jsx` | `src/modules/advisor/components/testDrive/PublicTestDrivePortal.jsx` |
| `src/components/public/customerPortalDates.js` | `src/modules/customer/components/customerPortalDates.js` |
| `src/components/public/luxe.css` | `src/modules/customer/components/luxe.css` |
| `src/components/public/portalContent.js` | `src/modules/customer/components/portalContent.js` |
| `src/components/public/portalPages.css` | `src/modules/customer/components/portalPages.css` |
| `src/components/public/publicPortal.css` | `src/modules/advisor/components/testDrive/publicPortal.css` |
| `src/components/roleplay/AdvisorAssignmentsView.jsx` | `src/modules/advisor/components/roleplay/AdvisorAssignmentsView.jsx` |
| `src/components/roleplay/AdvisorProgress.jsx` | `src/modules/advisor/components/roleplay/AdvisorProgress.jsx` |
| `src/components/roleplay/EvaluationScorecard.jsx` | `src/modules/advisor/components/roleplay/EvaluationScorecard.jsx` |
| `src/components/roleplay/FinishConfirmDialog.jsx` | `src/modules/advisor/components/roleplay/FinishConfirmDialog.jsx` |
| `src/components/roleplay/HistoryModal.jsx` | `src/modules/advisor/components/roleplay/HistoryModal.jsx` |
| `src/components/roleplay/ModeChooserDialog.jsx` | `src/modules/advisor/components/roleplay/ModeChooserDialog.jsx` |
| `src/components/roleplay/PracticeHistory.jsx` | `src/modules/advisor/components/roleplay/PracticeHistory.jsx` |
| `src/components/roleplay/PracticeRoom.jsx` | `src/modules/advisor/components/roleplay/PracticeRoom.jsx` |
| `src/components/roleplay/PracticeRoom.test.js` | `src/modules/advisor/components/roleplay/PracticeRoom.test.js` |
| `src/components/roleplay/PracticeRoomVoice.css` | `src/modules/advisor/components/roleplay/PracticeRoomVoice.css` |
| `src/components/roleplay/RoleplayView.jsx` | `src/modules/advisor/components/roleplay/RoleplayView.jsx` |
| `src/components/roleplay/ScenarioCatalog.jsx` | `src/modules/advisor/components/roleplay/ScenarioCatalog.jsx` |
| `src/components/roleplay/SkillHelpDialog.jsx` | `src/modules/advisor/components/roleplay/SkillHelpDialog.jsx` |
| `src/components/roleplay/TrainingPlans.jsx` | `src/shared/components/training/TrainingPlans.jsx` |
| `src/components/roleplay/TrainingTranscript.jsx` | `src/modules/advisor/components/roleplay/TrainingTranscript.jsx` |
| `src/components/roleplay/advisorProgress.css` | `src/modules/advisor/components/roleplay/advisorProgress.css` |
| `src/components/roleplay/modeChooser.css` | `src/modules/advisor/components/roleplay/modeChooser.css` |
| `src/components/roleplay/practiceRoom.css` | `src/modules/advisor/components/roleplay/practiceRoom.css` |
| `src/components/roleplay/roleplayFinish.css` | `src/modules/advisor/components/roleplay/roleplayFinish.css` |
| `src/components/roleplay/roleplayScorecard.css` | `src/modules/advisor/components/roleplay/roleplayScorecard.css` |
| `src/data/dashboardFallback.json` | `src/modules/advisor/data/dashboardFallback.json` |
| `src/data/faqData.js` | `src/modules/advisor/data/faqData.js` |
| `src/data/feeData.js` | `src/modules/advisor/data/feeData.js` |
| `src/data/policyData.js` | `src/modules/advisor/data/policyData.js` |
| `src/data/realUploadedDocs.js` | `src/modules/advisor/data/realUploadedDocs.js` |
| `src/data/requiredDocsData.js` | `src/modules/advisor/data/requiredDocsData.js` |
| `src/data/scenarioData.js` | `src/modules/advisor/data/scenarioData.js` |
| `src/data/scenariosFallback.json` | `src/modules/advisor/data/scenariosFallback.json` |
| `src/data/stationData.js` | `src/modules/advisor/data/stationData.js` |
| `src/data/vehicleData.js` | `src/modules/advisor/data/vehicleData.js` |
| `src/data/vehicleShowcaseData.js` | `src/modules/advisor/data/vehicleShowcaseData.js` |
| `src/hooks/localPracticeMedia.js` | `src/modules/advisor/hooks/localPracticeMedia.js` |
| `src/hooks/useDialogFocus.js` | `src/shared/hooks/useDialogFocus.js` |
| `src/hooks/useLoad.js` | `src/shared/hooks/useLoad.js` |
| `src/hooks/useLocalCamera.js` | `src/modules/advisor/hooks/useLocalCamera.js` |
| `src/hooks/usePushToTalk.js` | `src/modules/advisor/hooks/usePushToTalk.js` |
| `src/hooks/useRealtimeRoleplay.js` | `src/modules/advisor/hooks/useRealtimeRoleplay.js` |
| `src/lib/copilotStatus.js` | `src/modules/advisor/lib/copilotStatus.js` |
| `src/lib/id.js` | `src/modules/advisor/lib/id.js` |
| `src/realtime/client.js` | `src/shared/realtime/client.js` |
| `src/realtime/useChatSignals.js` | `src/shared/realtime/useChatSignals.js` |
| `src/realtime/useLiveEvent.js` | `src/shared/realtime/useLiveEvent.js` |
| `src/realtime/useNotifications.js` | `src/shared/realtime/useNotifications.js` |
| `src/utils/practiceNotices.js` | `src/modules/advisor/utils/practiceNotices.js` |
| `src/utils/practiceNotices.test.js` | `src/modules/advisor/utils/practiceNotices.test.js` |
| `src/utils/scoreFormat.js` | `src/shared/utils/scoreFormat.js` |
| `src/utils/trainingEvidence.js` | `src/shared/utils/trainingEvidence.js` |
