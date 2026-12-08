# VinFast AI Sales Coach

Frontend dùng Next.js App Router và React. Chạy FastAPI theo hướng dẫn trong README ở thư mục gốc trước khi chạy frontend.

```bash
cd frontend
npm ci
npm run dev
```

Mở http://localhost:3000. Next.js chuyển tiếp API, WebSocket và các endpoint kiểm tra trạng thái sang FastAPI tại http://127.0.0.1:8000. Đặt `AI_SALE_BACKEND_UPSTREAM` trong `.env.local` trước khi chạy `npm run dev` hoặc `npm run build` nếu backend dùng địa chỉ khác. Các cờ giao diện nằm trong `.env.example`.

- `src/app/` chứa layout, trang chính và màn hình phục hồi khi có lỗi.
- `src/app/_components/Workspace.jsx` điều phối phiên, giao diện theo vai trò và thông báo.
- `src/components/`, `src/hooks/` và `src/api/` chứa giao diện, hooks và API client.
- `src/styles/` chứa CSS dùng chung. `public/` chứa media và AudioWorklet phục vụ trực tiếp.

Chạy `npm run lint`, `npm test` và `npm run build` để xác minh frontend. `npm start` phục vụ bản build Next.js. Docker đặt `AI_SALE_STATIC_EXPORT=1` khi build để xuất `out/` cho Caddy.
