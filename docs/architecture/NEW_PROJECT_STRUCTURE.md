# Cấu trúc dự án sau refactor

Chỉ liệt kê thư mục mới hoặc thay đổi. Những phần giữ nguyên được ghi rõ.

## Backend: `backend/app`

```
core/
  permissions.py            role_value, current_copilot_user (advisor), knowledge_admin (manager)
modules/
  admin/
    router.py               /sales-copilot/manager/*            (router-level guard: manager)
    showroom_router.py      /sales-copilot/showroom-manager/*   (router-level guard: showroom_manager)
    schedule_router.py      /sales-copilot/manager/advisors/{id}/availability/*
    account_router.py       /auth/advisors*, /auth/showroom-managers*  (gắn vào router /auth)
    practice_review_router.py  /manager/*  (duyệt luyện tập, dashboard, kịch bản, kế hoạch, audit log)
    dependencies.py         require_manager(_identity), require_showroom_manager_identity, phạm vi showroom
    schemas.py, services.py
  advisor/
    router.py               CRM hội thoại, agenda, intelligence, chuyển lead, seed demo
    dependencies.py         get_current_user, require_qualified_advisor, require_conversation_access,
                            intelligence_store, require_transfer_actor
    schemas.py
  customer/
    router.py               /sales-copilot/public/*, /sales-copilot/customer/me*
    dependencies.py         require_customer, _portal
    services.py             _record_test_drive, _portal_assignment_result
    schemas.py
  shared/
    notifications_router.py /sales-copilot/notifications*
    dependencies.py         get_authenticated_identity
    lead_assignment.py      assignment_context (admin intake + public intake)
    http_errors.py          appointment_conflict
    practice_errors.py      lỗi chuẩn của Practice (trước ở api/)
    schemas.py
api/                        composition root + alias tương thích
  sales_copilot.py          ghép 5 router role dưới /sales-copilot, re-export tên cũ
  auth.py                   phiên đăng nhập; gọi register_account_admin_routes()
  recorded_practice.py      /practice/* (advisor); trả (practice, manager) như cũ
  copilot.py                /copilot/*; re-export current_copilot_user, knowledge_admin
  schedule_admin.py         alias → modules/admin/schedule_router
  practice_errors.py        alias → modules/shared/practice_errors
```

Giữ nguyên vị trí (lý do ở REFACTOR_REPORT §4):

- `services/`, `integrations/` (repository), `models/`.
- `agents/` (Copilot và Roleplay LangGraph), `knowledge/` (RAG): đây là tầng AI, vốn đã độc lập với role.
- `realtime/`, `config.py`, `security.py`, `observability.py`.

## Frontend: `frontend/src`

```
app/
  layout.jsx                SessionProvider bọc toàn bộ ứng dụng
  page.jsx                  / : đăng nhập/đăng ký → chuyển về trang của role
  _components/SignIn.jsx
  admin/layout.jsx          RoleGuard [manager, showroom_manager]
  admin/page.jsx            RoleGuard [manager]          → modules/admin/AdminWorkspace
  admin/showroom/page.jsx   RoleGuard [showroom_manager] → modules/admin/showroom/ShowroomManagerWorkspace
  advisor/layout.jsx        RoleGuard [advisor]
  advisor/page.jsx          → modules/advisor/AdvisorWorkspace
  customer/layout.jsx       RoleGuard [customer]
  customer/page.jsx         → modules/customer/CustomerWorkspace
modules/
  admin/       AdminWorkspace.jsx, showroom/, components/, layout/ManagerSidebar, api/{managerApi,adminSalesApi}
  advisor/     AdvisorWorkspace.jsx, layout/Header, components/{copilot,roleplay,knowledge,profile,charging,testDrive},
               api/{salesCopilotApi,copilotApi,practiceApi,salesKnowledgeApi}, hooks/, lib/, data/, utils/
  customer/    CustomerWorkspace.jsx, components/ (Customer Portal), api/customerPortalApi
shared/
  session/     SessionProvider, RoleGuard, SessionGate, NotificationCenter, roleRoutes
  api/         client, authApi, liveApi, copilotStream, publicApi, scenarioApi
  components/  common/, layout/{AccountMenu,NotificationDrawer}, auth/{LoginView,ChangePasswordView},
               training/TrainingPlans, WorkspacePrimitives
  hooks/       useLoad, useDialogFocus, agendaResource
  realtime/    client, useLiveEvent, useNotifications, useChatSignals
  utils/       scoreFormat, trainingEvidence
styles/, assets/            giữ nguyên
```

URL sau đăng nhập:

| Role | URL |
|---|---|
| manager | `/admin` |
| showroom_manager | `/admin/showroom` |
| advisor | `/advisor` |
| customer | `/customer` |

Bản static export (Docker + Caddy) sinh `admin.html`, `admin/showroom.html`, `advisor.html`, `customer.html`. Các file này được phục vụ bằng `try_files {path} {path}.html`, giống cấu hình đang có.
