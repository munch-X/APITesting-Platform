#!/usr/bin/env bash
# 后台启动平台（tar.gz 部署解压后一键运行；前端与 API 共用同一个端口）
# 用法：./scripts/start-server.sh [--port 8080] [--host 0.0.0.0]
# 端口优先级：--port > 环境变量 APP_PORT > .env 的 APP_PORT > 8080
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -d "$SCRIPT_DIR/../../backend" ]; then ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
else ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"; fi
cd "$ROOT"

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

PID_DIR="$ROOT/data/pids"
PID_FILE="$PID_DIR/server.pid"
# 平台运行日志默认写数据库（系统管理 → 运行日志）；此处仅保留启动阶段的标准输出，
# 用于数据库尚未就绪时排障，放在 data/ 下而不是单独的 logs/ 目录。
LOG_FILE="$ROOT/data/server.log"
mkdir -p "$PID_DIR" "$(dirname "$LOG_FILE")"

port_listening() { lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }

if port_listening "$APP_PORT"; then
  echo "[FAIL] 端口 $APP_PORT 已被占用。" >&2
  echo "       换一个端口启动：./scripts/start-server.sh --port 8081" >&2
  echo "       或修改 .env 中的 APP_PORT" >&2
  exit 1
fi

PY="${PYTHON_BIN:-$ROOT/.venv/bin/python}"
if [ ! -x "$PY" ]; then
  echo "[FAIL] 未找到 Python 环境：$PY，请先执行 ./scripts/install.sh" >&2
  exit 1
fi

nohup "$SCRIPT_DIR/serve.sh" --port "$APP_PORT" --host "$APP_HOST" >> "$LOG_FILE" 2>&1 &
echo $! > "$PID_FILE"

# 等待健康检查通过（最多 60 秒）
ok=0
for _ in $(seq 1 60); do
  if curl -s -m 2 -o /dev/null -w '%{http_code}' "http://127.0.0.1:${APP_PORT}/health" 2>/dev/null | grep -q '^200$'; then
    ok=1
    break
  fi
  sleep 1
done

if [ "$ok" != "1" ]; then
  echo "[FAIL] 启动超时，日志尾部（$LOG_FILE）：" >&2
  tail -20 "$LOG_FILE" >&2 || true
  echo "常见原因：数据库地址不可用（检查 .env 的 DATABASE_URL）、端口被占、依赖未安装。" >&2
  exit 1
fi

LAN_IPS="$(ifconfig 2>/dev/null | awk '/inet [0-9]/ && $2 !~ /^127\./ {print $2}' | sort -u || true)"
echo "================ 启动成功 ================"
echo "  本机访问   http://127.0.0.1:${APP_PORT}"
if [ -n "$LAN_IPS" ]; then
  echo "  其他设备   （用本机网卡 IP，不要填 127.0.0.1，也不要填虚拟机自己的 IP）"
  for ip in $LAN_IPS; do echo "             http://$ip:${APP_PORT}"; done
fi
echo "  API 文档   http://127.0.0.1:${APP_PORT}/docs"
echo "  健康检查   http://127.0.0.1:${APP_PORT}/health"
echo "  登录账号   ${DEFAULT_ADMIN_USERNAME:-admin}（口令见 .env 的 DEFAULT_ADMIN_PASSWORD）"
echo "  运行日志   系统管理 → 运行日志（数据库）"
echo "  启动输出   $LOG_FILE（仅数据库未就绪时排障用）"
echo "  停止服务   ./scripts/stop-server.sh"
echo "  改端口     ./scripts/start-server.sh --port 8081"
echo "=========================================="
