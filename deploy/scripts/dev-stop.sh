#!/usr/bin/env bash
# 停止 dev-start.sh 启动的服务（只按 PID 文件停止，不会影响其它进程）
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -d "$SCRIPT_DIR/../../backend" ]; then ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
else ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"; fi
PID_DIR="$ROOT/data/pids"
BACKEND_PORT="${BACKEND_PORT:-18000}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"
PG_PORT="${PG_PORT:-15432}"

listener_pid() {
  lsof -nP -iTCP:"$1" -sTCP:LISTEN 2>/dev/null | awk 'NR>1{print $2; exit}' || true
}

# 兼容旧版 dev-start.sh：PID 文件可能只记录了 shell 包装进程，真实服务还在监听端口。
# 先按 PID 停，再按端口兜底，保证重启时端口确实释放。
stop_service() {
  local name="$1" port="$2" pid_file="$PID_DIR/$name.pid" pid listener i
  pid="$(cat "$pid_file" 2>/dev/null || true)"
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
    kill "$pid" 2>/dev/null || true
    echo "已停止 $name (pid=$pid)"
  elif [ -n "$pid" ]; then
    echo "$name 记录的进程已不存在 (pid=$pid)"
  else
    echo "$name 无 PID 文件"
  fi
  rm -f "$pid_file"

  for i in $(seq 1 10); do
    listener="$(listener_pid "$port")"
    [ -z "$listener" ] && return 0
    if [ "$i" -eq 1 ]; then
      echo "  清理 $name 残留监听进程 (pid=$listener, 端口 $port)"
    fi
    kill "$listener" 2>/dev/null || true
    sleep 1
  done
  listener="$(listener_pid "$port")"
  if [ -n "$listener" ]; then
    echo "  [WARN] 端口 $port 仍被 pid=$listener 占用，请手动排查" >&2
  fi
}

for name in frontend backend postgres; do
  case "$name" in
    frontend) stop_service "$name" "$FRONTEND_PORT" ;;
    backend)  stop_service "$name" "$BACKEND_PORT" ;;
    postgres) stop_service "$name" "$PG_PORT" ;;
  esac
done
