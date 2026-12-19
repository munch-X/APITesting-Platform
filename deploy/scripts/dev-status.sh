#!/usr/bin/env bash
# 检查本地开发环境各服务是否可访问
set -uo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -d "$SCRIPT_DIR/../../backend" ]; then ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
else ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"; fi
PG_BIN="${PG_BIN:-/tmp/pg-local/postgresql@16/16.16/bin}"
LAN_IP="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)"

check_http() {
  local url="$1" name="$2" code
  code="$(curl --noproxy '*' -s -m 4 -o /dev/null -w '%{http_code}' "$url" 2>/dev/null || echo 000)"
  printf "  %-28s %-42s %s\n" "$name" "$url" "$code"
}

echo "=== 端口 ==="
for p in 15432 18000 5173; do
  printf "  :%-6s %s\n" "$p" "$(lsof -nP -iTCP:$p -sTCP:LISTEN 2>/dev/null | tail -1 | awk '{print $1" (pid "$2")"}' || true)"
done

echo "=== HTTP 探活 ==="
check_http "http://127.0.0.1:18000/health" "后端健康检查"
check_http "http://127.0.0.1:18000/docs" "后端接口文档"
check_http "http://127.0.0.1:5173/" "前端页面"
check_http "http://127.0.0.1:5173/health" "前端代理 /health"
[ -n "$LAN_IP" ] && check_http "http://$LAN_IP:5173/" "前端页面(局域网)"

echo "=== 登录接口 ==="
curl --noproxy '*' -s -m 5 -X POST http://127.0.0.1:5173/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"admin123456"}' | head -c 160
echo

echo "=== PostgreSQL ==="
if [ -x "$PG_BIN/pg_isready" ]; then
  "$PG_BIN/pg_isready" -h 127.0.0.1 -p 15432 -U postgres || true
else
  echo "  未找到 pg_isready：$PG_BIN"
fi

echo "=== 启动输出（尾部，平台运行日志见 系统管理 → 运行日志） ==="
for f in "$ROOT"/data/dev/*.log; do
  [ -f "$f" ] || continue
  echo "--- $(basename "$f") ---"
  tail -3 "$f"
done
