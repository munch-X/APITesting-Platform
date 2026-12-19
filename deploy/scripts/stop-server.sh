#!/usr/bin/env bash
# 停止由 scripts/start-server.sh 启动的服务
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -d "$SCRIPT_DIR/../../backend" ]; then ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
else ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"; fi
PID_FILE="$ROOT/data/pids/server.pid"

if [ ! -f "$PID_FILE" ]; then
  echo "未找到 $PID_FILE（服务可能未启动，或不是通过 start-server.sh 启动的）"
  exit 0
fi

PID="$(cat "$PID_FILE" 2>/dev/null || true)"
if [ -z "$PID" ] || ! kill -0 "$PID" 2>/dev/null; then
  echo "进程已不存在（pid=${PID:-?}），清理 pid 文件"
  rm -f "$PID_FILE"
  exit 0
fi

kill "$PID" 2>/dev/null || true
for _ in $(seq 1 15); do
  kill -0 "$PID" 2>/dev/null || break
  sleep 1
done
if kill -0 "$PID" 2>/dev/null; then
  echo "进程 $PID 未在 15 秒内退出，强制终止"
  kill -9 "$PID" 2>/dev/null || true
fi
rm -f "$PID_FILE"
echo "已停止（pid=$PID）"
