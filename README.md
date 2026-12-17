# 接口自动化测试平台（Python + mitmproxy）

一套**可运行**的企业级接口自动化测试平台：真实业务流量经 mitmproxy 采集 → 本地可靠队列 → 后端解析落库 → 接口资产 → 用例生成 → Pytest/HTTPX 执行 → 报告，覆盖 Web / Android / iOS / 微信小程序 / H5。

> 实现范围与真实执行情况见 [`docs/acceptance-report.md`](docs/acceptance-report.md)。本文中的命令均已在本项目实际执行验证。

---

## 1. 快速开始（本地开发）

### 一键启动（推荐）

```bash
cd <项目根目录>
./scripts/dev-start.sh     # PostgreSQL + 后端 + 前端，绑定 0.0.0.0，可重复执行
./scripts/dev-status.sh    # 查看端口/HTTP/登录/数据库状态
./scripts/dev-stop.sh      # 停止
```

启动后访问 **<http://127.0.0.1:5173>**（或 `http://localhost:5173`、任意本机 IP / 局域网 `http://<本机IP>:5173`，脚本会列出全部网卡地址），账号 `admin` / `admin123456`。
Vite 默认放行 `localhost` 与本机全部网卡 IP（`server.allowedHosts` 由 `os.networkInterfaces()` 生成，不再全放开任意 Host，避免 DNS rebinding）；后端 CORS 默认 `*` 放行任意来源但**不允许携带凭据**（本项目用 Bearer 令牌，不需要 Cookie），因此本机 IP、局域网地址都能访问；需要用自定义域名或收紧来源时，分别设置 `VITE_ALLOWED_HOSTS=a.com,b.com` 与 `.env` 中的 `CORS_ORIGINS=http://a.com,http://b.com`。
后端固定在 **18000** 端口（本机 8000 已被其它服务占用），前端代理默认指向 18000；如需改端口用 `VITE_API_TARGET=http://127.0.0.1:<端口> npm run dev`。
脚本默认使用验收环境解压的本地 PG 二进制 `/tmp/pg-local/postgresql@16/16.16/bin`；该目录被系统清理后，可用 `PG_BIN=/opt/homebrew/opt/postgresql@16/bin ./scripts/dev-start.sh`（需 `brew install postgresql@16`），或改走 `docker compose up -d --build`。

### 环境要求
- Python 3.12+（开发机实测 3.13.12）
- Node.js 20+（实测 22.23.4）
- **PostgreSQL 16**（阶段一确定技术栈；实机验收版本 16.16）
- 可选：Docker 24+ / mitmproxy 11+

### 后端

```bash
cd <项目根目录>
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env

cd backend
../.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 18000 --reload
```

- 接口文档：<http://127.0.0.1:18000/docs>
- 健康检查：<http://127.0.0.1:18000/health>
- 若 8000 端口空闲且想用它，启动前端时必须同时指定 `VITE_API_TARGET=http://127.0.0.1:8000`。
- 首次启动按 `.env` 自动创建管理员（默认 `admin` / `admin123456`，**生产必须修改**）。

### 前端

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173
```

开发模式（vite 配置 `server.host: 0.0.0.0`）已把 `/api` 与 `/health` 反向代理到 `127.0.0.1:18000`，因此前端页面在局域网 IP 下也能正常调用接口。生产构建：

```bash
npm run build      # 已实测通过（vue-tsc + vite build）
```

### 阶段一：从零开始（PostgreSQL 版，本次实机验收路径）

不使用 Docker、直接在开发机启动 PostgreSQL 时的完整步骤（本次已实际跑通）：

```bash
# 1) 数据库：初始化集群并启动服务（示例端口 15432）
initdb -D /tmp/pg-local/data -U postgres --auth=trust --no-instructions
postgres -D /tmp/pg-local/data -p 15432 -c listen_addresses=127.0.0.1
psql -h 127.0.0.1 -p 15432 -U postgres -d postgres -c "CREATE DATABASE mitm_platform;"

# 2) 迁移（DATABASE_URL 环境变量优先于 .env）
cd backend
DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1:15432/mitm_platform \
  ../.venv/bin/alembic upgrade head
DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1:15432/mitm_platform \
  ../.venv/bin/alembic current       # 0001_initial (head)

# 3) 后端（连接 PostgreSQL）
DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1:15432/mitm_platform \
  ../.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 18000

# 4) 前端（另一个终端）
cd ../frontend && npm install && npm run dev

# 5) 在 PostgreSQL 上跑同一套自动化测试
cd ../backend
TEST_DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1:15432/mitm_platform \
  ../.venv/bin/python -m pytest tests -q
```

连接池参数（`DB_POOL_SIZE=10` / `DB_MAX_OVERFLOW=20` / `DB_POOL_RECYCLE=1800` / `DB_POOL_TIMEOUT=30` / `DB_CONNECT_TIMEOUT=10`）在 `backend/app/db/base.py` 中通过 `QueuePool` 显式配置，可用环境变量覆盖；SQLite 下不生效。

### 录制真实站点示例（https://bzs.197.com/）

平台有两种流量入口：① 浏览器/客户端**经代理的真实抓包**；② 平台**主动发起真实请求并录制**（见下一节「一键链路测试」，无需客户端装 CA）。以必赞商户后台为例（本次已实机跑通）：

```bash
# 1) 页面「流量录制」→ 新建会话：目标站点填 https://bzs.197.com/ → 点「解析」
#    自动生成 domain_whitelist=["bzs.197.com"]，端口如 18899 → 创建 → 点「启动」
#    后端会启动 venv 内的 mitmdump 加载 mitm_addon/capture.py

# 2) 客户端把 HTTP 代理设为 http://127.0.0.1:18899（HTTPS 需安装 CA，见页面「CA 证书说明」）
#    命令行等价于：
curl --noproxy "" -x http://127.0.0.1:18899 -k https://bzs.197.com/
curl --noproxy "" -x http://127.0.0.1:18899 -k https://bzs.197.com/web-smp/menu/getMenu

# 3) 页面「流量管理」看原始请求响应，「接口资产」看归一化接口
#    （如 GET /web-smp/menu/getMenu），之后即可生成用例 / 执行 / 出报告
```

采集插件把流量先写入本地 SQLite 队列，再批量上报到 `CAPTURE_API_BASE`（默认由后端请求地址自动推导，如 `http://127.0.0.1:18000/api/v1`）；令牌失效、后端短暂不可达时指数退避补传，幂等由 `flow_id` 保证。
前端「启动命令」弹窗会直接给出可直接复制的启动命令与客户端验证命令。

### 一键链路测试（从登录接口跑通完整闭环）

针对「只录制不落地」的问题，页面「链路测试」/ `POST /api/v1/pipelines/run` 一键完成：

`主动调用 /web-smp/user/login/in` → `流量落库（token/密码脱敏）` → `归一化接口资产（Endpoint/Parameter/Schema）` → `提取 data.token 注入运行时上下文` → `录制业务接口 getAccountInfo` → `生成 12 条带业务断言的用例（正向/错误密码/鉴权/缺 source 必带头/结构/已录制接口冒烟）` → `编排登录→业务接口场景（参数关联）与测试计划` → `执行引擎回放` → `执行明细与报告`。

```bash
# 凭据：页面填写，或后端进程环境变量（不要写进代码；dev-start.sh 会加载 .env）
export BZ_USER='<你的账号>'
export BZ_PASSWORD='<你的密码>'
export ALLOWED_TARGET_HOSTS=bzs.197.com

TOKEN=$(curl -s -X POST http://127.0.0.1:18000/api/v1/auth/login \
  -H 'Content-Type: application/json' -d '{"username":"admin","password":"admin123456"}' \
  | python3 -c "import sys,json;print(json.load(sys.stdin)['data']['access_token'])")

# 只录制登录与业务接口（不生成用例/执行）
curl -s -X POST http://127.0.0.1:18000/api/v1/pipelines/run \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"mode":"record"}'

# 完整链路（本次实机：12 用例 + 2 场景步骤，14/14 通过）
curl -s -X POST http://127.0.0.1:18000/api/v1/pipelines/run \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"mode":"full"}'
```

配套接口：`GET /pipelines/overview`（链路现状）、`POST /pipelines/record`（任意接口主动录制为资产）。
接口调试页只列**已录制的接口资产**：`GET /debug/endpoints`、`GET /debug/endpoints/{id}/template` 从最近一条真实流量还原 Method/URL/Headers/Query/Body（敏感值替换为 `{{token}}` / `{{BZ_PASSWORD}}`，在「运行变量」中填值重放），发送时可勾选「同时录制到接口资产」或「保存为用例」。

安全约定：真实 token 与账号密码只在运行内存中通过执行引擎的 `extra_variables` 传递，不写入用例、环境变量、流量或日志；所有外发请求仍经 SSRF 白名单校验。

### 界面配置、系统管理与产品切换

平台界面不写死任何产品信息，切换测试产品只需改配置（不用改前端代码）：

- **工作台常驻**：侧栏顶部固定「工作台」入口，顶栏也有「工作台」快捷按钮，面包屑首项同样可回到工作台；工作台 6 张统计卡片点击直达对应模块，最近执行行点击直达该次报告。
- **系统管理五个标签页**（支持 `?tab=` 直达）：`运行配置`（只读环境变量）、`用户管理`、`审计日志`、`界面配置`、`关于`（技术栈与版本，技术栈不再出现在顶部）。
- **界面配置**（管理员可编辑，落库 `system_settings`，保存后即时生效）：平台名称、左上角主/副文案、Logo 文字、登录页标题/副标题/提示、演示账号文案、演示账号与密码、填入入口文案、页脚文案。副文案默认留空，所以顶部不再显示技术栈字样。
- **演示账号入口按配置显隐**：只有「演示账号」与「演示账号密码」同时填写，登录页才出现一键填入入口；只填其一或全部留空则隐藏，链接文案取「填入入口文案」（留空回退为「填入演示账号」）。演示账号密码请只填公开演示用途的账号（该字段会被公开接口返回；服务端已强制校验它不得与默认管理员或任何平台用户口令相同）。
- **流量管理操作列**用图标 + 悬浮文案（详情 / 重解析 / 删除），避免窄列中文字换行挤压。
- 公开接口 `GET /system/branding` 供登录页与布局读取；`PUT /system/branding` 仅管理员可写并记审计日志；`GET /system/about` 返回技术栈清单。
- **链路目标可配置**：`BZ_BASE_URL` / `PIPELINE_TARGET_NAME` / `PIPELINE_LOGIN_PATH` / `PIPELINE_BIZ_PATH` / `PIPELINE_BIZ_HEADERS` / `PIPELINE_TOKEN_PATH` 等写在 `.env`，页面上的接口路径与目标站点均由 `GET /pipelines/overview` 下发；详见 `.env.example`。
- **时间显示**：全站表格与详情统一 `YYYY-MM-DD HH:mm:ss`（导出 HTML/Excel 报告同样格式），由前端 `utils/format.ts` 统一处理，不做时区换算以免与库内 UTC naive 值产生偏差。

### 最小闭环验收

1. 登录 → 项目管理 → 新建项目。
2. 流量录制 → 新建会话 → 「启动命令」→ 在装有 mitmproxy 的机器执行（客户端设置 HTTP 代理）。
3. 流量管理 → 查看采集到的请求响应与脱敏结果。
4. 接口资产 → 人工修正动态路径、确认参数必填推断。
5. 测试用例 → 「从接口生成」（9 类候选，预期默认待确认）。
6. 测试执行 → 选环境发起执行 → 测试报告 → 导出 HTML / Excel。
7. AI 测试助手 → 分析接口 / 生成候选（必须人工审核后写入）。
8. 链路测试 → 「运行完整链路」→ 查看各阶段明细、用例/场景执行结果 → 跳转测试报告。

---

## 2. Docker 部署

```bash
cp .env.example .env
# 必须修改：SECRET_KEY、DEFAULT_ADMIN_PASSWORD、CAPTURE_API_TOKEN、POSTGRES_PASSWORD
docker compose up -d --build
docker compose logs -f backend
```

| 服务 | 地址 | 说明 |
|---|---|---|
| 前端 | <http://localhost:8080> | Nginx 托管，API 反向代理 |
| 后端 | <http://localhost:8000/docs> | FastAPI + Alembic 自动迁移 |
| PostgreSQL | localhost:5432 | 生产数据库（16） |
| Redis | — | 未接入（异步任务队列为后续项，Compose 不部署未使用组件） |

---

## 3. 目录结构

```
.
├── backend/                 FastAPI 后端
│   ├── app/
│   │   ├── api/v1/          15 个业务路由模块
│   │   ├── ai/              可插拔 AI 提供方（离线启发式 / OpenAI 兼容）
│   │   ├── core/            配置、异常、响应、安全、SSRF、日志
│   │   ├── db/              SQLAlchemy 2.x 模型与会话
│   │   ├── executor/        断言引擎 + 执行引擎
│   │   ├── repositories/    通用数据访问层
│   │   ├── services/        业务逻辑层
│   │   └── utils/           后端解析器
│   ├── migrations/          Alembic 迁移（0001 基线 / 0002 索引修正 / 0003 界面配置）
│   ├── scripts/             DDL 导出脚本
│   └── tests/               单元/API/DB/E2E/安全回归测试（46 项）
├── mitm_addon/              mitmproxy 独立采集插件
│   ├── capture.py           Addon 主入口
│   ├── buffer.py            SQLite 持久化队列 + 指数退避 + 死信
│   ├── uploader.py          批量上报线程
│   ├── parse.py             请求响应解析 / 指纹
│   └── redact.py            敏感字段脱敏
├── frontend/                Vue3 + TS + Element Plus 前端（13 个菜单）
├── scripts/                 一键启动 / 停止 / 状态检查（dev-start / dev-stop / dev-status）
├── docs/                    架构 / 数据库 / 接口 / 部署 / 用户 / 验收 / 原始需求
├── .github/workflows/ci.yml  GitHub Actions：pytest + 前端构建 + Compose 校验
├── .env.example             环境变量模板（真实 .env 不入库）
├── .gitignore               排除依赖、运行数据、日志与本地凭据
├── LICENSE                  MIT
├── SECURITY.md              安全策略与已落实防护清单
├── docker-compose.yml
└── requirements.txt
```

---

## 4. 关键设计约束（继承自需求）

- **四层数据独立**：原始流量 `http_flows`、接口资产 `api_endpoints`、用例 `test_cases`、执行记录 `test_executions` 分表并通过外键关联。
- **不丢流量**：采集插件先写本地 SQLite 队列，请求阶段不上报，响应覆盖后标记可上报；失败指数退避、幂等键、死信队列。
- **必填是推断**：抓包只能证明参数出现过，`required_inferred` 为推断值，`required_confirmed` 允许人工确认。
- **动态路径需审核**：只识别数字 / UUID / 长十六进制段，支持人工修正模板并检测指纹冲突。
- **SSRF 防护**：调试与执行仅允许白名单目标；拒绝环回 / 私网 / 链路本地 / 保留地址 / 云元数据地址；禁止自动跟随重定向。
- **禁止任意代码执行**：断言为声明式类型，自定义 Python 断言一律拒绝。
- **AI 不得直改正式断言**：AI 产出均为建议，只有人工勾选后才写入用例，且预期默认保持「待确认」。
- **敏感信息**：密码 PBKDF2 加盐存储；Token/Cookie 等字段脱敏；日志与审计不记录明文凭据。

---

## 4.1 安全与开源发布

安全自查与加固清单见 [`SECURITY.md`](SECURITY.md)，要点：

- **SQL 注入**：全量参数化查询；排序/筛选字段按模型列白名单；LIKE 通配符转义；异常响应不再回显 SQL 与堆栈。
- **XSS / 导出注入**：前端无 `v-html`；HTML 报告全字段转义并带 `sandbox` CSP；Excel 单元格中和 `= + - @` 公式前缀；`Content-Disposition` 文件名清洗。
- **SSRF**：仅 http/https、拒绝 userinfo 与云元数据/受限 IP、白名单授权、禁用自动重定向；`/debug/send` 需 editor 及以上角色。
- **认证与配置**：JWT + PBKDF2，登录失败限流；通配 CORS 不允许携带凭据；非本地环境使用弱默认 `SECRET_KEY` / 管理员口令 / 采集令牌时拒绝启动；演示凭据禁止与任何真实用户口令相同。

发布到 GitHub 前：

```bash
cp .env.example .env      # .env 已被 .gitignore 排除，不要提交
git init && git add . && git status --short   # 确认无 .venv / node_modules / *.db / logs / .env
docker compose config --quiet                 # 需先设置 SECRET_KEY 等必需变量
```

已补齐 `.gitignore`、`LICENSE`（MIT）、`SECURITY.md` 与 GitHub Actions CI（pytest + 前端构建 + Compose 校验）；`.env.example` 中不含任何真实账号或密码，链路测试账号需自行配置。

---

## 5. 测试

```bash
cd backend
../.venv/bin/python -m pytest tests -q
# 实测结果：46 passed（含链路、调试、界面配置契约与 11 项安全回归用例）

# 在 PostgreSQL 上运行同一套测试
TEST_DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1:15432/mitm_platform \
  ../.venv/bin/python -m pytest tests -q
```

测试覆盖：解析器、脱敏、持久化队列幂等/退避/死信、断言引擎、认证与权限、**阶段一全量 API**（健康检查、统一异常响应、日志脱敏、配置、项目/环境/环境变量/应用端完整 CRUD 与分页筛选、六种应用端类型）、流量批量入库幂等与资产生成、SSRF 拦截、端到端「录制→资产→用例→执行→报告→AI」、数据库表结构与软删除；`tests/test_security.py` 额外覆盖 SQL 注入负载、LIKE 通配符、异常不回显 SQL、XSS/HTML 转义、Excel 公式注入、SSRF 绕过、越权、演示凭据保护、安全响应头、登录限流与生产弱配置拒绝。

### 阶段一验收对照

| # | 要求 | 实现位置 | 验收 |
|---|---|---|---|
| 1 | 前后端完整项目目录 | `backend/`、`frontend/`、`mitm_addon/`、`docs/` | 已交付 |
| 2 | FastAPI 应用 | `backend/app/main.py` | `/docs`、`/health` 实测 200 |
| 3 | SQLAlchemy 2.x | `backend/app/db/base.py`、`models.py` | 19 张表映射 |
| 4 | PostgreSQL 连接池 | `base.py::_engine_kwargs` | 实测 `QueuePool size=10 overflow=20 recycle=1800 timeout=30` |
| 5 | Alembic 迁移 | `backend/migrations/` | PG 上 `upgrade head` → `0003_system_settings (head)` |
| 6 | 核心数据模型 | `backend/app/db/models.py` | 19 张表 / 唯一约束 / 索引 / 软删除 |
| 7 | 统一异常处理 | `core/errors.py` | 401/404/409/422/500 统一信封测试 |
| 8 | 统一日志 | `core/logging.py` | 文件 + 控制台 + 递归脱敏测试 |
| 9 | 配置管理 | `config.py` / `.env.example` | pydantic-settings，无硬编码凭据 |
| 10 | 健康检查 | `GET /health` | 实测 200 |
| 11 | Vue3 + TS + Element Plus | `frontend/` | `npm run build` 通过 |
| 12 | 登录页 + 基础布局 | `Login.vue`、`MainLayout.vue` | 登录接口实测通过 |
| 13 | 项目管理 CRUD | `api/v1/projects.py` | 自动化测试 + 代理冒烟 |
| 14 | 环境管理 CRUD | `api/v1/environments.py` | 自动化测试 + 代理冒烟 |
| 15 | 应用端管理 CRUD | `api/v1/applications.py` | 6 种类型自动化测试 + 代理冒烟 |
| 16 | Docker Compose 开发环境 | `docker-compose.yml` | `docker compose config` 合法 |

---

## 6. 已知限制与后续项

- 本地默认使用 SQLite（仅便于开发/测试）；生产必须切换 PostgreSQL 16（Docker Compose 已配置）。阶段一的 PostgreSQL 实机连接、迁移、CRUD 与全套测试已用本地 PostgreSQL 16.16 完成验收。
- Redis 异步任务队列尚未接入（当前执行为同步 HTTP 调用，结果即时持久化），因此 Compose 中不再部署未使用的 Redis 服务；登录失败限流为单进程内存实现，多实例部署需换共享存储。
- 本机的 Docker 镜像源拉取 `postgres:16-alpine` 超时（代理 502），因此 Compose 的整栈实机启动未跑；已改用本地 PostgreSQL 16.16 二进制完成同等实机验收。在可联网环境执行 `docker compose up -d --build` 即可跑通 Compose 整栈。
- 采集器进程由后端主机 `mitmdump` 启动；跨主机采集请使用「启动命令」手动运行（插件通过环境变量连接后端）。
- AI 外部提供方需配置 `AI_ENABLED=true` 与 `AI_BASE_URL/AI_API_KEY`；未配置时使用离线启发式引擎。
