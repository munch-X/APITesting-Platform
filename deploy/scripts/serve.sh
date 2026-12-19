#!/usr/bin/env bash
# 前台启动平台（后端同时托管前端构建产物，单端口对外）
# 用法：./scripts/serve.sh [--port 8080] [--host 0.0.0.0]
# 端口优先级：--port > 环境变量 APP_PORT > .env 的 APP_PORT > 8080
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -d "$SCRIPT_DIR/../../backend" ]; then ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
else ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"; fi

if [ -f "$ROOT/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  . "$ROOT/.env"
  set +a
fi

APP_HOST="${APP_HOST:-0.0.0.0}"
APP_PORT="${APP_PORT:-8080}"
while [ $# -gt 0 ]; do
  case "$1" in
    --port) APP_PORT="$2"; shift 2 ;;
    --port=*) APP_PORT="${1#*=}"; shift ;;
    --host) APP_HOST="$2"; shift 2 ;;
    --host=*) APP_HOST="${1#*=}"; shift ;;
    *) echo "未知参数：$1（支持 --port / --host）" >&2; exit 2 ;;
  esac
done

PY="${PYTHON_BIN:-$ROOT/.venv/bin/python}"
if [ ! -x "$PY" ]; then
  echo "未找到 Python 环境：$PY" >&2
  echo "请先执行 ./scripts/install.sh，或设置 PYTHON_BIN=/path/to/python" >&2
  exit 1
fi

if [ ! -f "$ROOT/frontend/dist/index.html" ]; then
  echo "[WARN] 未找到前端构建产物 frontend/dist，本次只提供 /api 与 /docs" >&2
fi

mkdir -p "$ROOT/data" "$ROOT/backend/data" "$ROOT/logs"
cd "$ROOT/backend"
echo "平台启动：http://${APP_HOST}:${APP_PORT}  （前端页面 + API 同端口）"
exec "$PY" -m uvicorn app.main:app --host "$APP_HOST" --port "$APP_PORT"
