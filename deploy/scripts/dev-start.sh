#!/usr/bin/env bash
# 一键启动本地开发环境：PostgreSQL 16 + FastAPI 后端 + Vue3 前端
# 用法：./deploy/scripts/dev-start.sh        （可重复执行，已启动的服务不会重复拉起）
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -d "$SCRIPT_DIR/../../backend" ]; then ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
else ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"; fi
cd "$ROOT"

# 可选本地配置（BZ_USER / BZ_PASSWORD / ALLOWED_TARGET_HOSTS 等），不提交到代码库
if [ -f "$ROOT/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  . "$ROOT/.env"
  set +a
fi

PG_BIN="${PG_BIN:-/tmp/pg-local/postgresql@16/16.16/bin}"
PG_DATA="${PG_DATA:-/tmp/pg-local/data}"
PG_PORT="${PG_PORT:-15432}"
BACKEND_PORT="${BACKEND_PORT:-18000}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"
DB_URL="postgresql+psycopg://postgres@127.0.0.1:${PG_PORT}/mitm_platform"
PID_DIR="$ROOT/data/pids"
# 平台日志默认落库；这里只保存各进程启动阶段的控制台输出，统一放 data/dev/ 下
LOG_DIR="$ROOT/data/dev"
mkdir -p "$PID_DIR" "$LOG_DIR"

port_listening() { lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }
wait_port() {
  local port="$1" name="$2" i
  for i in $(seq 1 30); do
    port_listening "$port" && { echo "  [OK] $name 已监听 :$port"; return 0; }
    sleep 1
  done
  echo "  [FAIL] $name 启动超时，日志：$LOG_DIR/$name.log" >&2
  return 1
}

echo "=== 1/5 PostgreSQL (端口 $PG_PORT) ==="
if [ ! -x "$PG_BIN/pg_isready" ]; then
  echo "未找到本地 PostgreSQL 二进制：$PG_BIN" >&2
  echo "请任选其一：" >&2
  echo "  a) brew install postgresql@16 后设置 PG_BIN=/opt/homebrew/opt/postgresql@16/bin" >&2
  echo "  b) 使用 Docker：docker compose -f deploy/docker-compose.yml up -d --build（见 deploy/docs/deployment.md）" >&2
  exit 1
fi
if "$PG_BIN/pg_isready" -h 127.0.0.1 -p "$PG_PORT" -U postgres >/dev/null 2>&1; then
  echo "  [OK] 已在运行，跳过"
else
  if [ ! -f "$PG_DATA/PG_VERSION" ]; then
    "$PG_BIN/initdb" -D "$PG_DATA" -U postgres --auth=trust --no-instructions >/dev/null
  fi
  "$PG_BIN/postgres" -D "$PG_DATA" -p "$PG_PORT" -k /tmp/pg-local \
    -c listen_addresses=127.0.0.1 >> "$LOG_DIR/postgres.log" 2>&1 &
  echo $! > "$PID_DIR/postgres.pid"
  for i in $(seq 1 30); do
    "$PG_BIN/pg_isready" -h 127.0.0.1 -p "$PG_PORT" -U postgres >/dev/null 2>&1 && break
    sleep 1
  done
  "$PG_BIN/pg_isready" -h 127.0.0.1 -p "$PG_PORT" -U postgres
fi

echo "=== 2/5 创建数据库 ==="
if [ "$("$PG_BIN/psql" -h 127.0.0.1 -p "$PG_PORT" -U postgres -d postgres -tAc \
      "SELECT 1 FROM pg_database WHERE datname='mitm_platform'")" != "1" ]; then
  "$PG_BIN/psql" -h 127.0.0.1 -p "$PG_PORT" -U postgres -d postgres \
    -c "CREATE DATABASE mitm_platform;"
else
  echo "  [OK] mitm_platform 已存在"
fi

echo "=== 3/5 Alembic 迁移 ==="
( cd "$ROOT/backend" && DATABASE_URL="$DB_URL" "$ROOT/.venv/bin/python" -m alembic upgrade head 2>&1 | tail -3 )

echo "=== 4/5 后端 FastAPI (端口 $BACKEND_PORT) ==="
if port_listening "$BACKEND_PORT"; then
  echo "  [OK] 已在运行，跳过"
else
  # exec 让 shell 直接替换为服务进程，保证 PID 文件记录的是真实监听进程，dev-stop.sh 才能停干净
  ( cd "$ROOT/backend" && exec env DATABASE_URL="$DB_URL" "$ROOT/.venv/bin/python" -m uvicorn \
      app.main:app --host 0.0.0.0 --port "$BACKEND_PORT" >> "$LOG_DIR/backend.log" 2>&1 ) &
  echo $! > "$PID_DIR/backend.pid"
  wait_port "$BACKEND_PORT" backend
fi

frontend_healthy() {
  # 端口活着不等于页面可用：Vite 进程异常时可能返回 500 错误页，需要重启。
  local code
  code="$(curl -s -o /dev/null -m 5 -w '%{http_code}' "http://127.0.0.1:$FRONTEND_PORT/" 2>/dev/null || true)"
  [[ "$code" == "200" ]]
}

echo "=== 5/5 前端 Vite (端口 $FRONTEND_PORT) ==="
if port_listening "$FRONTEND_PORT" && frontend_healthy; then
  echo "  [OK] 已在运行，页面正常"
else
  if port_listening "$FRONTEND_PORT"; then
    echo "  [WARN] 端口在监听但页面返回异常状态，重启前端"
    stale_pid="$(lsof -nP -iTCP:"$FRONTEND_PORT" -sTCP:LISTEN 2>/dev/null | awk 'NR>1{print $2; exit}')"
    [ -n "$stale_pid" ] && kill "$stale_pid" 2>/dev/null || true
    for i in $(seq 1 10); do port_listening "$FRONTEND_PORT" || break; sleep 1; done
  fi
  ( cd "$ROOT/frontend" && exec env VITE_DEV_PORT="$FRONTEND_PORT" \
      ./node_modules/.bin/vite --host 0.0.0.0 --port "$FRONTEND_PORT" \
      >> "$LOG_DIR/frontend.log" 2>&1 ) &
  echo $! > "$PID_DIR/frontend.pid"
  wait_port "$FRONTEND_PORT" frontend
fi

# 多网卡/虚拟网卡场景下列出全部非回环 IPv4：
#   127.0.0.1 仅本机可用；其他设备 / 虚拟机访问必须用本机网卡 IP（不要填虚拟机自己的 IP，也不要在别的机器上填 127.0.0.1）
LAN_IPS="$(ifconfig 2>/dev/null | awk '/inet [0-9]/ && $2 !~ /^127\./ {print $2}' | sort -u || true)"
echo
echo "================ 访问地址 ================"
echo "  本机浏览器   http://127.0.0.1:${FRONTEND_PORT}   （或 http://localhost:${FRONTEND_PORT}）"
if [ -n "$LAN_IPS" ]; then
  echo "  本机网卡 IP（其他设备 / 虚拟机访问用这些）："
  for lan_ip in $LAN_IPS; do echo "    http://$lan_ip:${FRONTEND_PORT}"; done
  echo "  提示：在虚拟机里访问时，请填宿主机的网卡 IP（如 bridge 网关 IP），"
  echo "        不要填虚拟机自己的 IP（那是访问虚拟机自己），也不要填 127.0.0.1。"
else
  echo "  [WARN] 未检测到非回环网卡 IP，其他设备暂时无法访问"
fi
echo "  后端文档   http://127.0.0.1:$BACKEND_PORT/docs"
echo "  健康检查   http://127.0.0.1:$BACKEND_PORT/health"
echo "  改端口     BACKEND_PORT=18080 FRONTEND_PORT=5273 ./deploy/scripts/dev-start.sh（先 ./deploy/scripts/dev-stop.sh）"
echo "  登录账号   ${DEFAULT_ADMIN_USERNAME:-admin}（密码见 .env / 环境变量，不在此打印）"
echo "  停止服务   ./deploy/scripts/dev-stop.sh"
echo "  查看状态   ./deploy/scripts/dev-status.sh"
echo "========================================="
