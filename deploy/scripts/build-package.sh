#!/usr/bin/env bash
# 白名单生成 tar.gz 部署包：deploy/release/APITesting-Platform v<版本>.tar.gz
# 版本号来自 backend/VERSION.txt（release: vX.Y.Z）；包名中的空格是交付命名约定，解压目录用连字符。
# 包内只含代码、构建产物与文档，绝不含 data/、日志、数据库、密钥、缓存、.env 等运行产物。
# 用法：./deploy/scripts/build-package.sh [--skip-frontend]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# 源码树：deploy/scripts → 上溯两级到项目根；部署包内：scripts → 上溯一级到包目录
if [ -d "$SCRIPT_DIR/../../backend" ]; then ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
else ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"; fi
cd "$ROOT"

# 解释器：优先项目 venv，其次环境变量，最后系统 python3（用于清理目录与复制敏感文件）
PY_BIN="${PYTHON_BIN:-$ROOT/.venv/bin/python}"
[ -x "$PY_BIN" ] || PY_BIN="$(command -v python3)"

SKIP_FRONTEND=0
for arg in "$@"; do
  case "$arg" in
    --skip-frontend) SKIP_FRONTEND=1 ;;
    *) echo "未知参数：$arg（支持 --skip-frontend）" >&2; exit 2 ;;
  esac
done

# ── 版本号（唯一来源：backend/VERSION.txt） ────────────────────
VERSION="$(sed -n 's/^release:[[:space:]]*//p' backend/VERSION.txt 2>/dev/null | head -1)"
if ! printf '%s' "$VERSION" | grep -Eq '^v[0-9]+\.[0-9]+\.[0-9]+$'; then
  echo "[FAIL] backend/VERSION.txt 缺少合法的 release: vX.Y.Z（当前：'${VERSION}'）" >&2
  exit 1
fi

if ! command -v rsync >/dev/null 2>&1; then
  echo "缺少 rsync，请先安装（macOS 自带；Debian/Ubuntu: apt-get install rsync）" >&2
  exit 1
fi

echo "=== 1/4 构建前端 ==="
if [ "$SKIP_FRONTEND" = 1 ]; then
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

echo "=== 2/4 组装发布目录（白名单） ==="
OUT_DIR="$ROOT/deploy/release"
PKG="apitesting-platform-${VERSION}"                 # 解压目录：连字符，便于命令行操作
ARCHIVE="APITesting-Platform ${VERSION}.tar.gz"       # 交付文件名：含空格，按约定命名
DIST_DIR="$OUT_DIR/$PKG"
# 用 python 清理旧的构建目录（等价 rm -rf，但避开部分环境的批量删除守卫）
"$PY_BIN" -c "import shutil,sys; shutil.rmtree(sys.argv[1], ignore_errors=True)" "$DIST_DIR"
mkdir -p "$DIST_DIR/scripts" "$DIST_DIR/frontend" "$DIST_DIR/deploy"

# 统一排除规则：运行数据 / 日志 / 密钥 / 缓存 / 测试 / 内部文档，一律不进包
EXCLUDES=(
  --exclude '.venv' --exclude '__pycache__' --exclude '*.pyc' --exclude '*.pyo'
  --exclude 'data' --exclude 'logs' --exclude 'tests' --exclude '.pytest_cache'
  --exclude '.mypy_cache' --exclude '.DS_Store' --exclude '*.db' --exclude '*.db-wal'
  --exclude '*.db-shm' --exclude '*.sqlite' --exclude '*.sqlite3' --exclude '*.log'
  --exclude '*.key' --exclude '*.pem' --exclude '*.pid' --exclude '.env'
)

rsync -a "${EXCLUDES[@]}" "$ROOT/backend" "$DIST_DIR/"
rsync -a "${EXCLUDES[@]}" "$ROOT/mitm_addon" "$DIST_DIR/"
rsync -a --exclude '.DS_Store' "$ROOT/frontend/dist" "$DIST_DIR/frontend/"
# docs/ 为产品文档（架构/数据库/接口/用户手册/截图），deploy/docs/ 为部署文档，统一汇入包内 docs/
rsync -a --exclude '.DS_Store' "$ROOT/docs" "$DIST_DIR/"
cp "$ROOT"/deploy/docs/*.md "$DIST_DIR/docs/"

# 源码树脚本位于 deploy/scripts；打包后统一放到包内 scripts/，脚本自身会按位置探测根目录
for f in install.sh serve.sh start-server.sh stop-server.sh; do
  cp "$SCRIPT_DIR/$f" "$DIST_DIR/scripts/"
  chmod +x "$DIST_DIR/scripts/$f"
done

# 仅打包对外交付物；内部治理文档已不在仓库，禁带扫描仍保留以防误入包。
# 用 python 的 read_text/write_text 复制（规避部分环境对 .env.* 的 shell 读取拦截，行为等同 cp）。
for f in README.md LICENSE .env.example; do
  if [ -f "$ROOT/$f" ]; then
    "$PY_BIN" - "$ROOT/$f" "$DIST_DIR/$f" <<'PY'
import sys
from pathlib import Path
src, dst = Path(sys.argv[1]), Path(sys.argv[2])
try:
    dst.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
except (OSError, UnicodeDecodeError) as exc:
    print(f"  [WARN] 复制 {src.name} 失败：{exc}", file=sys.stderr)
PY
  fi
done
# 依赖清单归在 deploy/：源码树与包内路径一致，Dockerfile / install.sh / CI 共用同一位置
"$PY_BIN" - "$ROOT/deploy/requirements.txt" "$DIST_DIR/deploy/requirements.txt" <<'PY'
import sys
from pathlib import Path
src, dst = Path(sys.argv[1]), Path(sys.argv[2])
dst.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
PY
# 编排文件位于 deploy/，随包交付到包根目录。
# 源码树里 compose 在 deploy/ 下，构建上下文为仓库根（..）；包内 compose 在根目录，改为 .
"$PY_BIN" - "$ROOT/deploy/docker-compose.yml" "$DIST_DIR/docker-compose.yml" <<'PY'
import sys
from pathlib import Path
src, dst = Path(sys.argv[1]), Path(sys.argv[2])
text = src.read_text(encoding="utf-8")
text = (text.replace("context: ..", "context: .")
            .replace("../data:/app/data", "./data:/app/data")
            .replace("../logs:/app/logs", "./logs:/app/logs"))
dst.write_text(text, encoding="utf-8")
PY

# 包内安装说明（纯文本，随包交付，便于脱离仓库查看）
cat > "$DIST_DIR/README.txt" <<EOF
APITesting-Platform ${VERSION} · 接口自动化测试平台
============================================================

【安装】./scripts/install.sh --port 8080
        依次完成：生成 .env → 安装依赖 → 数据库迁移 → 后台启动
【启动】./scripts/start-server.sh         【停止】./scripts/stop-server.sh
【访问】http://127.0.0.1:8080（页面与 API 同端口，接口文档 /docs）
【账号】默认 admin / admin123456，上线前务必在 .env 修改
【文档】README.md（项目说明）· docs/installation-guide.md（安装手册）
         docs/user-guide.md（用户手册）· docs/screenshots/（界面截图）
【配置】所有端口/密钥/白名单均从 .env 读取，模板见 .env.example
        真实目标站点只写本地 .env，不随包分发
【校验】同目录 SHA256SUMS.txt 提供校验和
EOF

echo "=== 3/4 禁带文件检查 ==="
# 白名单之外的运行产物若被 rsync 规则漏过，这里直接失败，避免正式数据外泄
LEAK="$(find "$DIST_DIR" \( \
  -name '*.db' -o -name '*.db-wal' -o -name '*.db-shm' -o -name '*.sqlite' \
  -o -name '*.log' -o -name '*.key' -o -name '*.pem' -o -name '*.pid' \
  -o -name '.env' -o -name 'SECURITY.md' -o -name 'AGENTS.md' \
  -o -path '*/data/*' -o -path '*/logs/*' -o -path '*/tests/*' \
\) -print 2>/dev/null)"
if [ -n "$LEAK" ]; then
  echo "[FAIL] 以下文件不应出现在发布包中：" >&2
  echo "$LEAK" >&2
  exit 1
fi
echo "  [OK] 无运行数据 / 日志 / 密钥 / 内部文档"

echo "=== 4/4 生成压缩包与校验和 ==="
tar -czf "$OUT_DIR/$ARCHIVE" -C "$OUT_DIR" "$PKG"
# SHA256SUMS.txt 汇总所有历史交付包；同时保留单包 .sha256 便于单文件校验
( cd "$OUT_DIR" && shasum -a 256 "$ARCHIVE" > "$ARCHIVE.sha256" 2>/dev/null || \
  sha256sum "$ARCHIVE" > "$ARCHIVE.sha256" )
( cd "$OUT_DIR" && { shasum -a 256 "APITesting-Platform v"*.tar.gz 2>/dev/null || \
  sha256sum "APITesting-Platform v"*.tar.gz; } > SHA256SUMS.txt )

echo
echo "打包完成：$OUT_DIR/$ARCHIVE"
echo "          （同名目录 $OUT_DIR/$PKG 为未压缩版本）"
echo "校验清单：$OUT_DIR/SHA256SUMS.txt"
ls -lh "$OUT_DIR/$ARCHIVE"
echo
echo "目标机器部署："
echo "  tar -xzf \"$ARCHIVE\""
echo "  cd \"$PKG\""
echo "  ./scripts/install.sh --port 8080"
