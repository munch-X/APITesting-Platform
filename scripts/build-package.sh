#!/usr/bin/env bash
# 生成 tar.gz 部署包：release/api-platform-<时间戳>.tar.gz
# 包内含：后端源码、前端构建产物 dist、采集插件、安装/启停脚本、文档与 .env 模板
# 用法：./scripts/build-package.sh [--skip-frontend]   （--skip-frontend 复用已有 frontend/dist）
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

SKIP_FRONTEND=0
for arg in "$@"; do
  case "$arg" in
    --skip-frontend) SKIP_FRONTEND=1 ;;
    *) echo "未知参数：$arg（支持 --skip-frontend）" >&2; exit 2 ;;
  esac
done

if ! command -v rsync >/dev/null 2>&1; then
  echo "缺少 rsync，请先安装（macOS 自带；Debian/Ubuntu: apt-get install rsync）" >&2
  exit 1
fi

echo "=== 1/3 构建前端 ==="
if [ "$SKIP_FRONTEND" = "1" ]; then
  echo "  [SKIP] 复用已有 frontend/dist"
else
  if [ ! -d "$ROOT/frontend/node_modules" ]; then
    ( cd "$ROOT/frontend" && npm install )
  fi
  ( cd "$ROOT/frontend" && npm run build )
fi
if [ ! -f "$ROOT/frontend/dist/index.html" ]; then
  echo "[FAIL] 缺少 frontend/dist/index.html，无法打包" >&2
  exit 1
fi

echo "=== 2/3 组装发布目录 ==="
VERSION="$(date +%Y%m%d%H%M)"
OUT_DIR="$ROOT/release"
PKG="api-platform-$VERSION"
# 直接组装在 release/<包名>/ 下（保留解压后的完整目录，便于核对；release/ 已被 gitignore）
DIST_DIR="$OUT_DIR/$PKG"
mkdir -p "$DIST_DIR/scripts" "$DIST_DIR/frontend"

rsync -a --exclude '.venv' --exclude '__pycache__' --exclude '*.pyc' \
  --exclude 'data' --exclude 'tests' --exclude '.pytest_cache' \
  "$ROOT/backend" "$DIST_DIR/"
rsync -a --exclude '__pycache__' --exclude '*.pyc' "$ROOT/mitm_addon" "$DIST_DIR/"
rsync -a "$ROOT/frontend/dist" "$DIST_DIR/frontend/"
rsync -a --exclude '.DS_Store' "$ROOT/docs" "$DIST_DIR/"

for f in install.sh serve.sh start-server.sh stop-server.sh; do
  cp "$ROOT/scripts/$f" "$DIST_DIR/scripts/"
  chmod +x "$DIST_DIR/scripts/$f"
done
for f in README.md LICENSE SECURITY.md requirements.txt .env.example docker-compose.yml; do
  if [ -f "$ROOT/$f" ]; then
    cp "$ROOT/$f" "$DIST_DIR/" 2>/dev/null || echo "  [WARN] 复制 $f 失败（权限受限），已跳过"
  fi
done

echo "=== 3/3 生成压缩包 ==="
tar -czf "$OUT_DIR/$PKG.tar.gz" -C "$OUT_DIR" "$PKG"
( cd "$OUT_DIR" && shasum -a 256 "$PKG.tar.gz" > "$PKG.tar.gz.sha256" 2>/dev/null || \
  sha256sum "$PKG.tar.gz" > "$PKG.tar.gz.sha256" )

echo
echo "打包完成：$OUT_DIR/$PKG.tar.gz（同名目录 $OUT_DIR/$PKG 为未压缩版本）"
ls -lh "$OUT_DIR/$PKG.tar.gz"
echo
echo "目标机器部署："
echo "  tar -xzf $PKG.tar.gz"
echo "  cd $PKG"
echo "  ./scripts/install.sh --port 8080     # 端口可改，也可直接改 .env 里的 APP_PORT"
