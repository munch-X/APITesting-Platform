#!/usr/bin/env bash
# tar.gz 部署包安装脚本（在解压后的目录里执行）：
#   1) 生成 .env（首次）  2) 创建虚拟环境并安装依赖  3) 数据库迁移  4) 后台启动
# 用法：./scripts/install.sh [--port 8080] [--host 0.0.0.0]
#                          [--no-deps] [--skip-migrate] [--no-start]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -d "$SCRIPT_DIR/../../backend" ]; then ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
else ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"; fi
cd "$ROOT"

PORT_ARG=""
HOST_ARG="0.0.0.0"
NO_DEPS=0
SKIP_MIGRATE=0
NO_START=0
while [ $# -gt 0 ]; do
  case "$1" in
    --port) PORT_ARG="$2"; shift 2 ;;
    --port=*) PORT_ARG="${1#*=}"; shift ;;
    --host) HOST_ARG="$2"; shift 2 ;;
    --host=*) HOST_ARG="${1#*=}"; shift ;;
    --no-deps) NO_DEPS=1; shift ;;
    --skip-migrate) SKIP_MIGRATE=1; shift ;;
    --no-start) NO_START=1; shift ;;
    -h|--help)
      grep -E '^#( |$)' "$0" | sed 's/^# \{0,1\}//' | head -8
      exit 0 ;;
    *) echo "未知参数：$1（--help 查看用法）" >&2; exit 2 ;;
  esac
done

echo "=== 1/4 配置文件 .env ==="
if [ ! -f "$ROOT/.env" ]; then
  cp "$ROOT/.env.example" "$ROOT/.env"
  echo "  [OK] 已从 .env.example 生成 .env"
else
  echo "  [OK] 已存在 .env，保留原有配置"
fi

if [ -n "$PORT_ARG" ]; then
  if grep -q '^APP_PORT=' "$ROOT/.env"; then
    tmp="$(mktemp)"
    awk -v p="$PORT_ARG" 'BEGIN{FS=OFS="="} /^APP_PORT=/{print "APP_PORT=" p; next} {print}' \
      "$ROOT/.env" > "$tmp" && mv "$tmp" "$ROOT/.env"
  else
    echo "APP_PORT=$PORT_ARG" >> "$ROOT/.env"
  fi
  echo "  [OK] 端口已写入 .env：APP_PORT=$PORT_ARG"
fi

# 读取 .env 作为后续步骤的默认值
set -a
# shellcheck disable=SC1091
. "$ROOT/.env"
set +a
APP_PORT="${APP_PORT:-8080}"
APP_HOST="$HOST_ARG"
PY_BASE="${PY_BASE:-python3}"

echo "=== 2/4 Python 依赖 ==="
if [ "$NO_DEPS" = "1" ]; then
  echo "  [SKIP] --no-deps：跳过创建虚拟环境与安装依赖"
else
  if [ ! -x "$ROOT/.venv/bin/python" ]; then
    "$PY_BASE" -m venv "$ROOT/.venv"
    echo "  [OK] 已创建虚拟环境 .venv"
  fi
  "$ROOT/.venv/bin/python" -m pip install -q --upgrade pip
  "$ROOT/.venv/bin/python" -m pip install -q -r "$ROOT/deploy/requirements.txt"
  echo "  [OK] 依赖安装完成"
fi

# 运行解释器：优先本包 .venv，其次外部 PYTHON_BIN，最后系统 python3
PYTHON="$ROOT/.venv/bin/python"
if [ ! -x "$PYTHON" ] && [ -n "${PYTHON_BIN:-}" ] && [ -x "${PYTHON_BIN}" ]; then
  PYTHON="$PYTHON_BIN"
fi
[ -x "$PYTHON" ] || PYTHON="$(command -v python3)"

echo "=== 3/4 数据库迁移 ==="
mkdir -p "$ROOT/data" "$ROOT/backend/data" "$ROOT/logs" "$ROOT/data/pids"
if [ "$SKIP_MIGRATE" = "1" ]; then
  echo "  [SKIP] --skip-migrate：跳过数据库迁移"
else
  if ( cd "$ROOT/backend" && "$PYTHON" -m alembic upgrade head ); then
    echo "  [OK] 迁移完成（$(printenv DATABASE_URL || true)）"
  else
    echo "  [FAIL] 数据库迁移失败：请检查 .env 的 DATABASE_URL 是否可连接" >&2
    exit 1
  fi
fi

if [ ! -f "$ROOT/frontend/dist/index.html" ]; then
  echo "  [WARN] 未找到 frontend/dist/index.html，部署包可能不完整" >&2
fi

echo "=== 4/4 启动服务 ==="
if [ "$NO_START" = "1" ]; then
  echo "  安装完成（未启动）。启动命令：./scripts/start-server.sh --port ${APP_PORT} --host ${APP_HOST}"
  exit 0
fi

exec "$SCRIPT_DIR/start-server.sh" --port "$APP_PORT" --host "$APP_HOST"
