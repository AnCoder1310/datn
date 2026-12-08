#!/bin/bash
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$project_dir"

backend_port="${BACKEND_PORT:-8000}"
frontend_port="${FRONTEND_PORT:-3000}"
python_bin=python3
if [ -x .venv/bin/python ]; then
    python_bin="$project_dir/.venv/bin/python"
fi

if [ ! -x frontend/node_modules/.bin/next ]; then
    echo "Chưa cài thư viện frontend. Chạy npm ci --prefix frontend trước." >&2
    exit 1
fi

"$python_bin" - "$backend_port" "$frontend_port" <<'PY'
import socket
import sys

ports = []
for name, value in zip(("BACKEND_PORT", "FRONTEND_PORT"), sys.argv[1:]):
    if not value.isascii() or not value.isdecimal() or len(value) > 5 or not 1 <= int(value) <= 65535:
        sys.exit(f"{name} phải là số nguyên từ 1 đến 65535.")
    ports.append((name, int(value)))

if ports[0][1] == ports[1][1]:
    sys.exit("BACKEND_PORT và FRONTEND_PORT phải khác nhau.")

for name, port in ports:
    try:
        with socket.socket() as listener:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind(("127.0.0.1", port))
    except OSError as error:
        sys.exit(f"Không thể dùng cổng {port} ({name}): {error.strerror}. Hãy chọn cổng khác hoặc kiểm tra quyền mở cổng.")
PY

backend_pid=
frontend_pid=
cleanup() {
    for pid in "$frontend_pid" "$backend_pid"; do
        if [ -n "$pid" ]; then
            kill -TERM "$pid" 2>/dev/null || true
        fi
    done
    for pid in "$frontend_pid" "$backend_pid"; do
        if [ -n "$pid" ]; then
            wait "$pid" 2>/dev/null || true
        fi
    done
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "Đang khởi chạy FastAPI tại http://127.0.0.1:$backend_port"
"$python_bin" -m uvicorn backend.app.main:app --reload --reload-dir backend --host 127.0.0.1 --port "$backend_port" &
backend_pid=$!

echo "Đang khởi chạy Next.js tại http://localhost:$frontend_port"
(
    cd frontend
    export AI_SALE_BACKEND_UPSTREAM="http://127.0.0.1:$backend_port"
    # Use Webpack in development to avoid Turbopack CSS hot-update failures.
    exec node node_modules/next/dist/bin/next dev --webpack --hostname 127.0.0.1 --port "$frontend_port"
) &
frontend_pid=$!

while kill -0 "$backend_pid" 2>/dev/null && kill -0 "$frontend_pid" 2>/dev/null; do
    sleep 1
done

if kill -0 "$backend_pid" 2>/dev/null; then
    service=Next.js
    stopped_pid="$frontend_pid"
    frontend_pid=
else
    service=FastAPI
    stopped_pid="$backend_pid"
    backend_pid=
fi
status=0
wait "$stopped_pid" || status=$?
echo "$service đã dừng. Đang tắt tiến trình còn lại do script khởi chạy." >&2
exit "$status"
