# Quy tắc phụ thuộc

## Backend (`backend/app`)

```
api/  (composition root + alias tương thích)
 │
 ├──► modules/admin ──┐
 ├──► modules/advisor ┼──► modules/shared ──► core ──► models, observability
 ├──► modules/customer┘          │
 │                               ▼
 └──────────────► services/, integrations/ (repository), agents/, knowledge/ (AI), realtime/
```

| Quy tắc | Kiểm bởi |
|---|---|
| Module role (`modules/admin`, `advisor`, `customer`) **không** import module role khác | `tests/test_architecture/test_dependency_rules.py::test_role_module_never_imports_another_role` |
| `modules/shared` không import module role nào | `…::test_shared_module_never_imports_a_role_module` |
| `core` không import `modules` hay `api` | `…::test_core_depends_on_nothing_above_it` |
| `modules` không import ngược lên `api` (`api` chỉ ghép router và giữ alias cũ) | `…::test_modules_do_not_depend_on_the_http_api_package` |
| Không có vòng import ở mức module trong toàn bộ `backend.app` | `…::test_no_import_cycles_between_backend_packages` |
| Router mới không được mở thêm kết nối DB trực tiếp. Danh sách nợ kỹ thuật hiện có (`known_debt`) chỉ được giảm, không được tăng | `…::test_role_routers_keep_data_access_out_of_new_modules` |

Phân vai các lớp trong một module role:

- `router.py`: khai báo endpoint, dependency quyền, gọi service/repository và map lỗi sang HTTP.
- `schemas.py`: chỉ chứa model Pydantic để validate.
- `dependencies.py`: chứa kiểm tra role và ownership.
- `services.py`: chứa use case và nghiệp vụ của role đó.
- Repository nằm ở `integrations/` và chỉ truy cập dữ liệu.

## Frontend (`frontend/src`)

```
app/  (route: /, /admin, /admin/showroom, /advisor, /customer)
 │
 ├──► modules/admin ──┐
 ├──► modules/advisor ┼──► shared/ (api client, session, realtime, components, hooks, utils)
 └──► modules/customer┘
```

| Quy tắc | Kiểm bởi |
|---|---|
| Mọi import tương đối đều resolve được | `tests/architecture.test.mjs` |
| Module role không import module role khác | `tests/architecture.test.mjs` |
| `shared/` không import `modules/` hay `app/` | `tests/architecture.test.mjs` |
| Mỗi vùng role có route riêng, được bọc `RoleGuard` với đúng danh sách role | `tests/architecture.test.mjs`, `tests/roleRouting.test.mjs` |
| API client của role chỉ gọi endpoint thuộc vùng role đó | `tests/architecture.test.mjs` |

Khi một component cần dùng cho hai role:

- Đưa component vào `shared/`.
- Phần khác nhau giữa hai role được truyền vào qua prop. Ví dụ `TrainingPlans` nhận `api={{ load, save, archive }}`.
- Component không tự đoán role.
