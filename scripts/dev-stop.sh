#!/usr/bin/env bash
# 停止 dev-start.sh 启动的服务（只按 PID 文件停止，不会影响其它进程）
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PID_DIR="$ROOT/data/pids"

for name in frontend backend postgres; do
  f="$PID_DIR/$name.pid"
  if [ -f "$f" ]; then
    pid="$(cat "$f")"
    if kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
      echo "已停止 $name (pid=$pid)"
    else
      echo "$name 进程已不存在 (pid=$pid)"
    fi
    rm -f "$f"
  else
    echo "$name 无 PID 文件，跳过"
  fi
done
