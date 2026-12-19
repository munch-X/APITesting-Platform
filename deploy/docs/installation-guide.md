# APITesting-Platform 安装操作手册

> 适用版本：1.0.0　|　文档用途：从零安装、配置、验证与日常运维
> 平台把真实业务流量变成可回归接口用例：录制 → 接口资产 → 调试 → 用例 → 场景/计划 → 执行 → 报告。

---

## 目录

1. [选择安装方式](#1-选择安装方式)
2. [方式 A：tar.gz 单端口部署（推荐）](#2-方式-atar.gz-单端口部署推荐)
3. [方式 B：源码开发启动](#3-方式-b源码开发启动)
4. [方式 C：Docker Compose 部署](#4-方式-cdocker-compose-部署)
5. [首次登录与初始化配置](#5-首次登录与初始化配置)
6. [配置项参考](#6-配置项参考)
7. [采集机（流量录制端）部署](#7-采集机流量录制端部署)
8. [备份与恢复](#8-备份与恢复)
9. [升级](#9-升级)
10. [故障排查](#10-故障排查)

---

## 1. 选择安装方式

| 方式 | 适用场景 | 目标机依赖 | 对外端口 |
|---|---|---|---|
| **A. tar.gz 部署包** | 内网服务器、测试/生产单机 | Python 3.12+（无需 Node） | 页面与 API 共用 1 个端口，默认 `8080` |
| **B. 源码一键启动** | 本机开发调试 | Python 3.12+、Node 18+、PostgreSQL 16 | 前端 `5173` / 后端 `18000` / 数据库 `15432` |
| **C. Docker Compose** | 生产、多组件编排 | Docker + Compose | 前端 `8080` / 后端 `8000` / 数据库 `5432` |

**最简路径**：开发机执行打包脚本 → 把 `.tar.gz` 拷到目标机 → 解压 → 执行 `install.sh`。目标机不需要 Node、不需要 Nginx。

---

## 2. 方式 A：tar.gz 单端口部署（推荐）

### 2.1 在开发机打包

```bash
cd <项目目录>
./deploy/scripts/build-package.sh
# 版本号读自 backend/VERSION.txt（当前 v1.0.0）
# 产物：deploy/release/APITesting-Platform v1.0.0.tar.gz（文件名含空格）
#       deploy/release/APITesting-Platform v1.0.0.tar.gz.sha256
#       deploy/release/SHA256SUMS.txt（所有交付包校验和）
```

包内包含：`backend/`（源码，不含测试与运行数据）、`frontend/dist/`（已构建静态页面）、`mitm_addon/`、`scripts/`（安装与启停）、`deploy/requirements.txt`（Python 依赖）、`docs/`（含本文档与操作截图）、`README.md`、`README.txt`（包内速查）、`LICENSE`、`.env.example`、`docker-compose.yml`。

> 若前端源码未变、只是想重新出包，可用 `./deploy/scripts/build-package.sh --skip-frontend` 复用现有 `frontend/dist`。
> 采用白名单打包：不含 `data/`、数据库、日志、密钥、`.env` 与任何内部过程文档。脚本会二次扫描，发现这些文件立即失败。

把 `.tar.gz`、`.sha256` 和 `SHA256SUMS.txt` 一起拷到目标机（文件名含空格，scp 时需引号）：

```bash
scp "deploy/release/APITesting-Platform v1.0.0.tar.gz" \
    "deploy/release/APITesting-Platform v1.0.0.tar.gz.sha256" \
    deploy/release/SHA256SUMS.txt user@目标机:/opt/
```

### 2.2 在目标机安装

```bash
# 可选：校验完整性（在包所在目录执行，文件名含空格要加引号）
shasum -a 256 -c "APITesting-Platform v1.0.0.tar.gz.sha256"

# ① 解压（解压目录为连字符形式，便于命令行操作）
tar -xzf "APITesting-Platform v1.0.0.tar.gz"
cd apitesting-platform-v1.0.0

# ② 一键安装（建 .env → 装依赖 → 迁移数据库 → 后台启动）
./scripts/install.sh --port 8080
```

`install.sh` 依次完成四步：

| 步骤 | 动作 | 说明 |
|---|---|---|
| 1/4 | 生成 `.env` | 首次从 `.env.example` 复制；已有 `.env` 则保留；`--port` 会写回 `APP_PORT` |
| 2/4 | 创建 `.venv` 并安装依赖 | 使用 `python3 -m venv` + `python -m pip`，不依赖控制台脚本 |
| 3/4 | 数据库迁移 | `alembic upgrade head`；默认 SQLite（`backend/data/platform.db`），生产请改 `DATABASE_URL` |
| 4/4 | 后台启动 | 调用 `start-server.sh`，轮询 `/health` 直到返回 200 后打印访问地址 |

看到 `================ 启动成功 ================` 即安装完成。

### 2.3 验证安装

```bash
# 健康检查（应返回 {"code":0,...,"data":{"status":"up"}}）
curl http://127.0.0.1:8080/health

# 接口文档
curl http://127.0.0.1:8080/docs

# 浏览器打开（本章截图中的界面即为此页面）
#   http://127.0.0.1:8080              本机
#   http://<目标机网卡IP>:8080          其他设备
```

> 其他设备访问时填**目标机的网卡 IP**，不是 `127.0.0.1`；在虚拟机里访问时填宿主机网卡 IP，不是虚拟机自己的 IP。

### 2.4 日常运维命令

| 操作 | 命令 |
|---|---|
| 后台启动 | `./scripts/start-server.sh` 或 `./scripts/start-server.sh --port 9090` |
| 前台启动（systemd / 容器） | `./scripts/serve.sh --port 8080 --host 0.0.0.0` |
| 停止 | `./scripts/stop-server.sh` |
| 改默认端口 | 编辑 `.env` 的 `APP_PORT=9090` 后重启 |
| 只安装不启动 | `./scripts/install.sh --no-start` |
| 跳过依赖 / 迁移 | `./scripts/install.sh --no-deps` / `--skip-migrate` |

- 端口优先级：命令行 `--port` > 环境变量 `APP_PORT` > `.env` 的 `APP_PORT` > `8080`。
- PID：`data/pids/server.pid`；平台运行日志默认写入数据库（系统管理 → 运行日志），启动阶段的控制台输出在 `data/server.log`。
- systemd 示例：

```ini
[Service]
WorkingDirectory=/opt/apitesting-platform
ExecStart=/opt/apitesting-platform/scripts/serve.sh --port 9090
Restart=always
```

---

## 3. 方式 B：源码开发启动

```bash
cd <项目目录>
./deploy/scripts/dev-start.sh     # 启动 PostgreSQL + 后端 + 前端，可重复执行
./deploy/scripts/dev-status.sh    # 端口 / 健康检查 / 登录 / 数据库探活
./deploy/scripts/dev-stop.sh      # 停止
```

| 组件 | 地址 | 说明 |
|---|---|---|
| 前端页面 | `http://127.0.0.1:5173` | Vite 监听 `0.0.0.0`，局域网设备用本机网卡 IP |
| 后端接口 | `http://127.0.0.1:18000` | `/docs` 为 OpenAPI 文档 |
| PostgreSQL | `127.0.0.1:15432` | 库 `mitm_platform` |

改端口：先 `./deploy/scripts/dev-stop.sh`，再 `BACKEND_PORT=18080 FRONTEND_PORT=5273 ./deploy/scripts/dev-start.sh`。
前端代理需同步：`VITE_API_TARGET=http://127.0.0.1:18080 npm run dev`。

> macOS / Linux 上如果 `.venv` 是从别的项目拷来的，控制台脚本的 shebang 可能指向旧路径。本项目的脚本统一用 `python -m alembic` / `python -m pip` 规避该问题，不要直接调用 `.venv/bin/alembic`。

---

## 4. 方式 C：Docker Compose 部署

```bash
cp .env.example .env
# 必须修改：SECRET_KEY、DEFAULT_ADMIN_PASSWORD、CAPTURE_API_TOKEN、POSTGRES_PASSWORD
# 建议修改：ALLOWED_TARGET_HOSTS（允许调试的目标域名白名单）
docker compose up -d --build
docker compose ps
docker compose logs -f backend
```

- 后端容器启动时会先执行 `alembic upgrade head` 再启动 uvicorn。
- Nginx 把 `/api`、`/health` 代理到 `backend:8000`，前端对外默认 `8080`。
- 数据卷：PostgreSQL `pgdata`、宿主机 `./data` 映射到后端；平台运行日志存数据库，不挂载 `./logs`。
- 端口可通过 `.env` 调整：`APP_PORT`（前端）、`BACKEND_PORT`（后端）、`POSTGRES_PORT`（数据库）。

---

## 5. 首次登录与初始化配置

1. 打开页面进入登录页（见 README 图 1），输入默认管理员 `admin` / `admin123456`。
2. **生产环境第一步**：在 `.env` 修改 `DEFAULT_ADMIN_PASSWORD` 并重启，再用新口令登录。
3. 进入「系统管理 → 界面配置」，可修改平台名称、Logo 文字、登录页标题与提示；保存立即生效，无需改代码。
4. 进入「项目管理」新建项目，再进入「环境管理」新建环境并填写 Base URL——这是后续录制、调试、执行的前置条件。
5. 确认「系统管理 → 运行配置」中的目标站点、白名单与令牌符合预期。

> 登录页的「演示账号一键填入」入口，只有在「界面配置」同时填写了演示账号与演示密码时才显示。

---

## 6. 配置项参考

模板见项目根目录 `.env.example`，完整说明见 [README 第 3 节](../../README.md#3-配置速查env模板见-env)。

### 必改项（生产）

| 变量 | 默认值 | 生产建议 |
|---|---|---|
| `ENV` | `local` | `prod`（弱默认密钥/口令会拒绝启动） |
| `SECRET_KEY` | 占位值 | 随机长字符串 |
| `DEFAULT_ADMIN_PASSWORD` | `admin123456` | 强口令 |
| `CAPTURE_API_TOKEN` | 占位值 | 随机字符串，采集端保持一致 |
| `DATABASE_URL` | `sqlite:///./data/platform.db` | PostgreSQL 连接串 |

### 常用项

| 变量 | 说明 |
|---|---|
| `APP_PORT` | tar.gz 单端口部署的对外端口 |
| `ALLOWED_TARGET_HOSTS` | 允许调试/执行/链路访问的域名，逗号分隔，支持 `.example.com` |
| `ALLOW_PRIVATE_NETWORK` | 默认 `false`；确需访问内网目标时设 `true` |
| `BZ_BASE_URL` / `BZ_USER` / `BZ_PASSWORD` | 链路测试目标站点与默认凭据 |
| `PIPELINE_*` | 链路目标名称、登录/业务接口路径、必带头、token 取值路径 |
| `CAPTURE_API_BASE` | 留空时自动按请求地址推导（适配任意端口/局域网） |
| `AI_ENABLED` / `AI_BASE_URL` / `AI_API_KEY` / `AI_MODEL` | 可选外部 AI 模型，未配置走离线启发式 |
| `DB_POOL_*` | PostgreSQL 连接池参数 |
| `LOG_TO_DB` / `LOG_TO_FILE` | 运行日志默认写数据库；需额外落盘时把 `LOG_TO_FILE` 设为 `true` |
| `LOG_DIR` / `LOG_RETENTION_DAYS` | 文件日志目录（默认 `./logs`，仅开启文件日志时创建）与数据库日志保留天数（默认 7） |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | 登录令牌有效期，默认 1440 分钟 |

---

## 7. 采集机（流量录制端）部署

采集机独立部署，不依赖后端服务进程；流量先写入本机 SQLite 队列，后端短暂不可达会指数退避补传，重启不丢流量。

```bash
# 采集机需要 Python 3.12 + mitmproxy
pip install mitmproxy
export CAPTURE_API_BASE=http://<后端地址>:8080/api/v1
export CAPTURE_API_TOKEN=<与后端 .env 一致>
export CAPTURE_ID=<平台生成的会话 capture_id>
export CAPTURE_PROJECT_ID=<项目ID>
export CAPTURE_APPLICATION_ID=<应用端ID>
export CAPTURE_BUFFER_DB=./data/capture_buffer.db
mitmdump -s /path/to/mitm_addon/capture.py --listen-port 8888 --set flow_detail=0
```

平台「流量录制 → 新建会话 → 启动命令」会自动生成上述命令（令牌脱敏），直接复制执行即可。

客户端把 HTTP 代理设为 `http://<采集机IP>:8888`，访问 `http://mitm.it` 安装并信任 CA 证书；之后在被测页面正常操作，流量会出现在「流量管理」。

---

## 8. 备份与恢复

```bash
# SQLite（tar.gz 默认）
cp backend/data/platform.db backup/platform_$(date +%F).db

# PostgreSQL（Docker 部署）
docker compose exec -T postgres pg_dump -U postgres -Fc mitm_platform > backup_$(date +%F).dump

# PostgreSQL 恢复
cat backup_YYYY-MM-DD.dump | docker compose exec -T postgres \
  pg_restore -U postgres -d mitm_platform --clean --if-exists
```

备份还应包含：`.env`（含密钥，单独安全存放）与 `data/`（含数据库及启动输出）；运行日志已存于数据库，随数据库一并备份。

---

## 9. 升级

```bash
# 源码部署
git pull
./deploy/scripts/dev-stop.sh && ./deploy/scripts/dev-start.sh   # 或重新打包部署

# Docker 部署
git pull
docker compose up -d --build
# 后端容器自动执行 alembic upgrade head
```

tar.gz 部署：重新打包并覆盖发布目录，保留原 `.env` 与 `data/`，执行 `./scripts/install.sh`（检测到已有 `.env` 会保留）。

---

## 10. 故障排查

| 现象 | 排查顺序 |
|---|---|
| 启动失败 / 端口占用 | `lsof -nP -iTCP:8080 -sTCP:LISTEN` 查占用；换 `--port 8081` 或改 `.env` 的 `APP_PORT` |
| `/health` 超时 | 看 `data/server.log` 启动输出与「系统管理 → 运行日志」；检查 `DATABASE_URL` 是否可连、依赖是否装齐 |
| 前端空白 / 500 | 确认 `frontend/dist/index.html` 存在；浏览器控制台看报错；确认 `/api` 指向后端 |
| 其他设备访问被拒 | 用运行平台那台机器的**网卡 IP**；macOS 防火墙放行 node / Python 入站 |
| 登录后又跳登录页 | 检查 `ACCESS_TOKEN_EXPIRE_MINUTES` 与服务器/本机时钟 |
| 采集不到流量 | 客户端代理、CA 证书、目标域名白名单、采集机能否访问上报地址（用启动弹窗里的「验证命令」自测） |
| 上报 401 | 采集机与后端的 `CAPTURE_API_TOKEN` 不一致 |
| 调试/执行被 403 | SSRF 策略拦截：把目标域名加入 `ALLOWED_TARGET_HOSTS`；内网目标另设 `ALLOW_PRIVATE_NETWORK=true` |
| 执行全部 error | 检查目标环境可达性、JSON 请求体格式、白名单 |
| 登录页没有演示账号按钮 | 「界面配置」里演示账号与演示密码必须同时填写 |

更多部署细节见 [部署手册](deployment.md)，功能操作见 [README](../../README.md#2-系统操作指南) 与 [用户手册](../../docs/user-guide.md)。
