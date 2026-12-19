# 部署手册

> 面向操作的完整安装步骤、验证命令与排障清单见 [安装操作手册](installation-guide.md)；本文保留部署架构与历史验收细节。

## 1. 本地开发部署（已验证）

推荐一键启动（PostgreSQL + 后端 + 前端，均绑定 `0.0.0.0`）：

```bash
./deploy/scripts/dev-start.sh     # 端口 15432 / 18000 / 5173
./deploy/scripts/dev-status.sh    # 探活：端口、HTTP、登录、PG
./deploy/scripts/dev-stop.sh      # 停止
```

端口不写死：`BACKEND_PORT` / `FRONTEND_PORT` 可用环境变量或 `.env` 覆盖（如 `BACKEND_PORT=18080 FRONTEND_PORT=5273 ./deploy/scripts/dev-start.sh`），Vite 读取 `VITE_DEV_PORT`/`FRONTEND_PORT` 并带 `strictPort`（被占用直接报错，不会悄悄换端口）。

手工分步启动（等价路径）：

```bash
# 1) Python 环境
python3 -m venv .venv
.venv/bin/python -m pip install -r deploy/requirements.txt
cp .env.example .env

# 2) 后端（默认 18000；本机 8000 已被其它服务占用）
cd backend
../.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 18000 --reload

# 3) 前端（vite 已配置 host 0.0.0.0 且默认代理 18000）
cd ../frontend
npm install
npm run dev
```

如需改用其它后端端口，启动前端时同步指定代理目标：

```bash
../.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000  # 仅当 8000 空闲
cd ../frontend && VITE_API_TARGET=http://127.0.0.1:8000 npm run dev
```

验证：

```bash
curl http://127.0.0.1:18000/health
# {"code":0,...,"data":{"status":"up","version":"1.0.0","env":"local"}}
curl http://127.0.0.1:5173/health          # 前端代理链路
curl http://<本机局域网IP>:5173/           # 局域网入口

cd backend && ../.venv/bin/python -m pytest tests -q
# 24 passed（SQLite）

# 在已启动的 PostgreSQL 上跑同一套测试
TEST_DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1:15432/mitm_platform \
  ../.venv/bin/python -m pytest tests -q
# 24 passed（PostgreSQL）

cd frontend && npm run build
# ✓ built
```

## 1.1 PostgreSQL 直连部署（阶段一实机验收路径）

不依赖 Docker 镜像时，可用本地 PostgreSQL 16 完成相同部署（本次已实测 16.16）：

```bash
# 初始化并启动（端口可自定义，避免与已有服务冲突）
initdb -D /tmp/pg-local/data -U postgres --auth=trust --no-instructions
postgres -D /tmp/pg-local/data -p 15432 -c listen_addresses=127.0.0.1
psql -h 127.0.0.1 -p 15432 -U postgres -d postgres -c "CREATE DATABASE mitm_platform;"

# 迁移 + 启动后端
cd backend
export DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1:15432/mitm_platform
../.venv/bin/python -m alembic upgrade head
../.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 18000
```

验收结果：`alembic current → 0004_system_logs (head)`；22 张表（21 业务 + `alembic_version`，含 `system_settings` 与 `system_logs`）；`QueuePool size=10 max_overflow=20`；`TEST_DATABASE_URL` 指向该库时 50 项测试全部通过；经前端 Vite 代理完成项目 / 环境 / 应用端（web/android/ios/miniapp/h5）CRUD 冒烟。

## 1.2 tar.gz 单端口部署（推荐；目标机无需 Node）

后端会自动托管 `frontend/dist`（SPA 回退 `index.html`），因此部署后**前端页面与 API 共用同一个端口**，无需 Nginx。

### 打包（开发机 / CI，有 Node 环境）

```bash
./deploy/scripts/build-package.sh
# 版本号读自 backend/VERSION.txt（当前 v1.0.0）
# 产物：deploy/release/APITesting-Platform v1.0.0.tar.gz（文件名含空格）+ 同名 .sha256 + deploy/release/SHA256SUMS.txt
# （deploy/release/ 已被 .gitignore 忽略；同名解压目录 apitesting-platform-v1.0.0 可留作核对）
```

包内结构：`backend/`（不含 tests 与运行数据）、`frontend/dist/`、`mitm_addon/`、`scripts/{install,serve,start-server,stop-server}.sh`、`deploy/requirements.txt`、`docs/`、`README.md`、`README.txt`、`.env.example`。白名单打包，绝不含 `data/`、数据库、日志、密钥、`.env` 与内部过程文档。

### 安装与启动（目标机，Python 3.12+）

```bash
# 文件名含空格，tar 与 cd 都要加引号；解压目录为连字符形式
tar -xzf "APITesting-Platform v1.0.0.tar.gz"
cd apitesting-platform-v1.0.0
shasum -a 256 -c "APITesting-Platform v1.0.0.tar.gz.sha256"   # 可选校验
./scripts/install.sh --port 8080
```

`install.sh` 依次完成：
1. 首次运行时由 `.env.example` 生成 `.env`；带 `--port` 时写回 `APP_PORT`；
2. 创建 `.venv` 并安装 `deploy/requirements.txt`；
3. `alembic upgrade head` 迁移数据库（默认 SQLite，开箱即用；生产请改 `.env` 的 `DATABASE_URL` 为 PostgreSQL 连接串）；
4. 调用 `scripts/start-server.sh` 后台启动，并等待 `/health` 返回 200 后打印访问地址。

### 端口与常用命令（端口不写死）

| 操作 | 命令 |
|---|---|
| 指定端口安装/启动 | `./scripts/install.sh --port 9090` |
| 后台启动（读 `.env` 的 `APP_PORT`） | `./scripts/start-server.sh` 或 `--port 9090` |
| 前台运行（systemd / 容器友好） | `./scripts/serve.sh --port 9090 --host 0.0.0.0` |
| 停止 | `./scripts/stop-server.sh` |
| 改默认端口 | 编辑 `.env` 的 `APP_PORT=9090` |
| 只安装不启动 / 跳过依赖或迁移 | `./scripts/install.sh --no-start` / `--no-deps` / `--skip-migrate` |

- 端口优先级：命令行 `--port` > 环境变量 `APP_PORT` > `.env` 的 `APP_PORT` > `8080`。
- 启动脚本会输出本机与全部网卡访问地址；进程 PID 在 `data/pids/server.pid`。平台运行日志默认写入数据库（系统管理 → 运行日志）；启动阶段的控制台输出在 `data/server.log`，仅在数据库尚未就绪时用于排障。
- 验证：`curl http://127.0.0.1:9090/health`、浏览器打开 `http://<服务器IP>:9090/`（`/dashboard` 刷新直接进入，不会 404）。
- systemd 示例：`ExecStart=/opt/apitesting-platform/scripts/serve.sh --port 9090`，`WorkingDirectory=/opt/apitesting-platform`。

## 2. 生产部署（Docker Compose）

```bash
cp .env.example .env
# 必须修改：SECRET_KEY、DEFAULT_ADMIN_PASSWORD、CAPTURE_API_TOKEN、POSTGRES_PASSWORD
# 生产建议：ALLOWED_TARGET_HOSTS 填写允许调试的目标域名
docker compose up -d --build
docker compose ps
docker compose logs -f backend
```

- 后端启动命令会先执行 `alembic upgrade head` 再启动 uvicorn。
- 前端 Nginx 将 `/api` 与 `/health` 代理到 `backend:8000`。
- 数据卷：PostgreSQL `pgdata`、宿主机 `./data` 映射到后端（平台日志默认存数据库，不再挂载 `./logs`；Redis 异步队列未接入，故不部署未使用的服务）。
- 端口可改（`.env`）：`APP_PORT`（前端对外，默认 8080）、`BACKEND_PORT`（后端对外，默认 8000）、`POSTGRES_PORT`（数据库对外，默认 5432）。

### 环境变量说明（关键项）

| 变量 | 说明 |
|---|---|
| `DATABASE_URL` | 本地默认 SQLite；Docker 中由 compose 注入 PostgreSQL 连接串 |
| `DB_POOL_SIZE` | PostgreSQL 连接池常驻连接数（默认 10） |
| `DB_MAX_OVERFLOW` | 连接池允许的超额连接数（默认 20） |
| `DB_POOL_RECYCLE` | 连接回收秒数（默认 1800） |
| `DB_POOL_TIMEOUT` | 获取连接等待秒数（默认 30） |
| `DB_CONNECT_TIMEOUT` | libpq 建连超时秒数（默认 10，迁移同样生效） |
| `TEST_DATABASE_URL` | 可选：让 pytest 全套用例跑在指定数据库上（如 PostgreSQL） |
| `LOG_TO_DB` | 运行日志写入数据库，在「系统管理 → 运行日志」查看（默认 true） |
| `LOG_TO_FILE` | 是否额外落盘 `LOG_DIR/platform.log`（默认 false，不生成 `logs/` 目录） |
| `LOG_DIR` | 文件日志目录（默认 `./logs`，仅 `LOG_TO_FILE=true` 时创建） |
| `LOG_RETENTION_DAYS` | 运行日志保留天数（默认 7，启动时自动清理超期记录） |
| `SECRET_KEY` | JWT 签名密钥，生产必须更换 |
| `DEFAULT_ADMIN_PASSWORD` | 首次启动创建的管理员密码 |
| `CAPTURE_API_TOKEN` | 采集插件上报令牌，需与采集机环境变量一致 |
| `ALLOWED_TARGET_HOSTS` | 允许调试/执行的目标主机白名单（逗号分隔） |
| `ALLOW_PRIVATE_NETWORK` | 是否允许私网地址（默认 false） |
| `MAX_BODY_SIZE` | 单条请求/响应体大小上限（默认 2 MiB） |
| `AI_ENABLED` / `AI_BASE_URL` / `AI_API_KEY` | 外部 AI 模型配置，未配置时离线 |

## 3. 采集机部署

采集机需要 Python 3.12 + mitmproxy：

```bash
pip install mitmproxy
export CAPTURE_API_BASE=http://<后端地址>:8000/api/v1
export CAPTURE_API_TOKEN=<与后端一致>
export CAPTURE_ID=<会话 capture_id>
export CAPTURE_PROJECT_ID=<项目ID>
export CAPTURE_APPLICATION_ID=<应用端ID>
export CAPTURE_BUFFER_DB=./data/capture_buffer.db
mitmdump -s /path/to/mitm_addon/capture.py --listen-port 8888 --set flow_detail=0
```

平台「流量录制 → 启动命令」会生成对应命令与环境变量（令牌脱敏）。客户端设置代理后访问 `http://mitm.it` 安装 CA 证书。

## 4. 数据库备份与恢复

```bash
# 备份
docker compose exec -T postgres pg_dump -U postgres -Fc mitm_platform > backup_$(date +%F).dump

# 恢复
cat backup_YYYY-MM-DD.dump | docker compose exec -T postgres pg_restore -U postgres -d mitm_platform --clean --if-exists
```

## 5. 升级

```bash
git pull
docker compose up -d --build
# 后端容器启动时自动执行 alembic upgrade head
```

## 6. 故障排查

| 现象 | 排查 |
|---|---|
| 采集不到流量 | 检查代理设置、CA 证书、域名白名单和静态资源过滤；看采集进程输出 `data/logs/capture_*.log`，平台运行日志看「系统管理 → 运行日志」 |
| 上报 401 | 采集机与后端的 `CAPTURE_API_TOKEN` 不一致 |
| 查询无数据 | 确认项目/环境筛选条件；默认分页从第 1 页开始 |
| 调试被 403 | 目标地址被 SSRF 策略拦截，配置 `ALLOWED_TARGET_HOSTS` |
| 前端空白 | 检查浏览器控制台；确认 `/api` 代理指向后端 |
| 执行全部 error | 检查目标环境是否可达、JSON 请求体格式、SSRF 白名单 |
