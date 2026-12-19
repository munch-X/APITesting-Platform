# APITesting-Platform · 接口自动化测试平台

> 一套**完整、可运行**的接口自动化测试平台：把真实业务流量变成可回归接口用例，打通 **录制 → 接口资产 → 调试 → 用例 → 场景/计划 → 执行 → 报告** 全链路。**全中文界面**，产品名、Logo、登录文案均可在「系统设置 → 界面配置」中修改，不写死在代码里。
>
> 面向接口回归、老旧系统接口梳理与自动化测试平台选型：一套可直接部署使用的闭环工具，开箱即可完成录制、接口资产、用例生成、执行与报告。

- **当前版本**：v1.0.0（唯一来源 [`backend/VERSION.txt`](backend/VERSION.txt)，发布包为 `APITesting-Platform v1.0.0.tar.gz`）
- **本地访问**：按「六、快速开始」启动后打开 `http://127.0.0.1:5173`（源码开发）或 `http://<服务器IP>:8080`（部署包）
- **功能截图**：见下方「三、功能截图」，6 张均为**脱敏演示数据**，无真实业务接口与执行记录
- **开箱说明**：仓库与发布包均不含任何真实站点、凭据、数据库或运行日志；链路目标默认是 `example.com` 示例值，真实值只在本地 `.env` 覆盖
- **详细操作**：[部署专区](deploy/README.md) · [安装操作手册](deploy/docs/installation-guide.md) · [用户手册](docs/user-guide.md) · [部署手册](deploy/docs/deployment.md)

---

## 一、为什么会有这个项目

接口测试的痛点往往不在「发一个请求」，而在**资产与用例的割裂**：

- 抓包工具录到的流量躺在本地，接口文档靠人工补，改一次接口就要翻一遍历史；
- 用例靠手写维护，参数、断言、鉴权散落各处，换个人就跑不起来；
- 断言依赖脚本，业务同学改不动；执行结果和接口资产对不上，报告更少有人回头看；
- 现成平台要么重到需要一整套基础设施，要么只有登录页的 demo。

本项目把上面这条链路做成**一套开箱即用的闭环**：采集插件把真实流量回传到平台，平台自动归一化为接口资产并推断参数；从接口一键生成用例候选，人工确认预期后编排成场景与计划；执行引擎跑完直接出报告。换一个产品时，只需改配置里的目标站点、路径与白名单，无需改代码。

---

## 二、技术栈

| 层 | 选型 |
|---|---|
| 后端 | Python 3.12+、FastAPI、SQLAlchemy 2.x、Alembic、Pydantic |
| 前端 | Vue 3、TypeScript、Vite、Element Plus、Pinia |
| 流量采集 | mitmproxy 插件（独立进程，SQLite 缓冲 + 指数退避补传） |
| 数据库 | SQLite（开箱即用）/ PostgreSQL 16（生产） |
| 执行与断言 | 内置执行器 + 声明式断言（状态码 / JSON 路径 / 包含等），支持变量提取 |
| AI 扩展 | 可选 OpenAI 兼容模型；未配置时走离线启发式 |
| 部署 | tar.gz 单端口（前端由后端托管，目标机无需 Node）/ Docker Compose / 源码开发 |
| 协议 | MIT（见 `LICENSE`） |

---

## 三、功能截图（Screenshots）

> 以下截图取自独立的脱敏演示库，覆盖「登录 → 工作台 → 录制 → 链路 → 用例 → 报告」主链路。

### 登录页

品牌 Logo、标题与账号密码输入；演示账号入口由「界面配置」控制，未配置时自动隐藏。

![登录页](docs/screenshots/01-login.png)

### 工作台

核心资产统计与最近执行；统计卡片可点击直达对应模块，报告入口可直达该次执行详情。

![工作台](docs/screenshots/02-dashboard.png)

### 流量录制

新建会话、解析目标域名白名单、复制采集机启动命令；采集插件本地缓冲，后端短暂不可达不丢流量。

![流量录制](docs/screenshots/06-capture.png)

### 链路测试

一键跑通「录制登录 → 提取 token → 记录业务接口 → 生成用例 → 编排场景/计划 → 执行 → 报告」，凭据只在本次运行内存中使用。

![链路测试](docs/screenshots/03-pipeline.png)

### 测试用例

按业界通用测试设计方法（等价类划分、边界值、判定表、状态转换、场景法、幂等性、契约、鲁棒性、安全、性能 10 类方法论）从接口一键生成最多 36 类候选用例，其中等价类 10 类（有效/无效等价类、布尔两值、选填省略、格式错误、负数、零值、纯空白、空集合）、边界值 12 类（上下界、经典 min-1/min+1/max-1/max+1 取点、字符串长度 255/256、集合单元素、分页边界、中文/emoji/组合字符），另含必填缺失、类型错误、特殊字符注入、鉴权失效、重复提交幂等、状态码与响应结构契约、状态冲突、异常业务流、时延基线等；每类用例在 `request_config._design` 中记录设计方法论、等价类或边界点、目标参数与理由，预期结果默认「待确认」，人工确认后才写入。

![测试用例](docs/screenshots/04-cases.png)

### 测试报告

汇总执行总数、通过率、响应时间、失败排名与趋势；每条执行可导出 HTML / Excel 报告。

![测试报告](docs/screenshots/05-reports.png)

---

## 四、核心功能

**流量采集与治理**

- 录制会话管理、采集机启动命令生成、上报令牌校验
- 自动脱敏 Authorization / Cookie / password 等敏感字段
- 流量详情、重解析为接口资产、静态资源过滤

**接口资产与调试**

- 流量归一化为接口；数字、UUID、长十六进制段标记为动态路径候选
- 参数必填为**推断值**，可人工确认；路径模板支持指纹冲突校验
- 接口调试自动带出真实请求模板，敏感值替换为 `{{token}}` 等占位符；外发请求受 SSRF 白名单约束

**多端接口支持（不只 Web）**

- 「应用端管理」统一登记 Web、Android、iOS、微信小程序、H5 与其它端，记录包名 / AppID
- 各端分别提供代理配置、CA 证书信任与 SSL Pinning 注意事项；采集会话绑定应用端后，启动命令弹窗自动展示对应接入指引
- 调试与用例生成可按端型注入该端默认请求头（User-Agent、`X-Client-Type`、App 版本 / 设备号、小程序 `X-WX-Client` 等），显式填写的请求头优先
- 小程序端说明覆盖微信开发者工具代理、真机证书完全信任、合法域名与 `wx.login` 登录态回放
- 方法论目录 `GET /api/v1/cases/design-methods`、端型画像 `GET /api/v1/applications/client-profiles` 均可查询

**用例、场景与计划**

- 按 10 类业界通用测试设计方法论生成最多 36 类候选用例；等价类划分 10 类、边界值分析 12 类（经典 min-1 / min / min+1 / max-1 / max / max+1、字符串长度 255 / 256、集合规模、分页、多字节字符边界），声明式断言（状态码 / JSON 路径 / 包含），无需自定义脚本
- 业务场景多步骤编排，支持步骤间参数提取与关联
- 测试计划把用例组合成套件并绑定环境，统一批量执行

**执行与报告**

- 执行明细展示每条用例的请求/响应摘要、耗时、断言明细与失败原因
- 汇总总数、通过、失败、平均 / P95 耗时；支持查看执行日志
- 报告含失败排名、执行趋势与接口维度统计，可导出 HTML / Excel

**一键链路测试与 AI 助手**

- 「仅录制登录接口」与「运行完整链路」两种模式，自动完成从录制到报告的全过程
- AI「分析接口」「生成用例候选」产出均为**建议**，需人工勾选确认后才写入资产/用例

**系统管理**

- 用户与角色管理、审计日志、运行日志（默认落库，可筛选/分页/清理）、运行配置只读查看
- 界面配置实时生效：平台名称、Logo 文案、登录页标题/副标题/提示、演示账号、页脚文案

---

## 五、目录结构

```
APITesting-Platform/
├─ backend/          FastAPI 后端（api/v1 路由、services 业务、executor 执行与断言、
│                    db 模型与迁移、core 安全/SSRF/日志、tests 测试）
├─ frontend/         Vue3 + TS + Element Plus 前端（views 页面、stores 状态）
├─ mitm_addon/       mitmproxy 采集插件（流量解析、脱敏、SQLite 缓冲、批量上报）
├─ deploy/           部署专区（与业务代码物理分离）
│  ├─ scripts/       dev-start/status/stop（开发）+ install/serve/start-server/
│  │                stop-server/build-package（部署与打包）
│  ├─ docs/          installation-guide.md（安装操作手册）/ deployment.md（部署手册）
│  ├─ requirements.txt  Python 依赖（Dockerfile / install.sh / CI 共用）
│  ├─ docker-compose.yml  PostgreSQL + 后端 + Nginx 编排
│  └─ release/       打包产物（tar.gz + SHA256SUMS.txt，已忽略不入库）
├─ docs/             架构 / 数据库 / 接口 / 用户手册 / 操作截图
├─ .env.example      配置模板（所有密钥、端口、白名单均从环境变量注入）
└─ LICENSE           MIT
```

> 仓库内不含 `.env`、真实凭据、数据库文件与日志；内部治理文档不随仓库与部署包分发。

---

## 六、快速开始

### 方式一：tar.gz 部署包（推荐，单端口）

```bash
# ① 开发机打包（有 Node 环境；版本号读自 backend/VERSION.txt）
./deploy/scripts/build-package.sh
# 产物：deploy/release/APITesting-Platform v1.0.0.tar.gz（文件名含空格）
#       deploy/release/SHA256SUMS.txt（所有交付包校验和）

# ② 目标服务器（只需 Python 3.12+，不需要 Node）
# 文件名含空格，tar 与 cd 都要加引号；解压目录为连字符形式 apitesting-platform-v1.0.0
tar -xzf "APITesting-Platform v1.0.0.tar.gz"
cd apitesting-platform-v1.0.0
./scripts/install.sh --port 8080
# 依次完成：生成 .env → 安装依赖 → 数据库迁移 → 后台启动
```

> 发布包采用**白名单打包**，只含代码、前端构建产物、采集插件、脚本与文档；绝不含 `data/`、数据库、日志、密钥或 `.env`。`SHA256SUMS.txt` 可用于校验完整性：`shasum -a 256 -c SHA256SUMS.txt`。

打开 `http://<服务器IP>:8080`。页面与 API 共用同一端口，无需 Nginx；换端口用 `--port 9090` 或改 `.env` 的 `APP_PORT`。日常命令：`./scripts/start-server.sh`（启动）、`./scripts/stop-server.sh`（停止）。

### 方式二：源码开发启动

```bash
./deploy/scripts/dev-start.sh     # 启动 PostgreSQL + 后端 + 前端，可重复执行
./deploy/scripts/dev-status.sh    # 探活：端口 / 健康检查 / 登录 / 数据库
./deploy/scripts/dev-stop.sh      # 停止
```

页面 `http://127.0.0.1:5173`，接口文档 `http://127.0.0.1:18000/docs`。

### 方式三：Docker Compose

```bash
cp .env.example .env   # 修改 SECRET_KEY / DEFAULT_ADMIN_PASSWORD / CAPTURE_API_TOKEN / POSTGRES_PASSWORD
docker compose up -d --build
```

### 重启服务（改完代码后必看）

**源码开发（PostgreSQL + 后端 18000 + 前端 5173）**

```bash
# 整体重启（后端 Python 代码或前端配置变更后用这个）
./deploy/scripts/dev-stop.sh
./deploy/scripts/dev-start.sh
./deploy/scripts/dev-status.sh    # 探活：端口 / 健康检查 / 登录 / 数据库

# 只重启后端（等端口释放后再拉起；dev-start.sh 会自动跳过已运行的 PostgreSQL 和前端）
kill "$(cat data/pids/backend.pid)"
while lsof -nP -iTCP:18000 -sTCP:LISTEN >/dev/null 2>&1; do sleep 1; done
./deploy/scripts/dev-start.sh

# 只重启前端
kill "$(cat data/pids/frontend.pid)"
while lsof -nP -iTCP:5173 -sTCP:LISTEN >/dev/null 2>&1; do sleep 1; done
./deploy/scripts/dev-start.sh
```

> - 后端 uvicorn 没有热重载：`backend/` 下任何 Python 改动都要重启后端才生效（包括新增数据库日志处理器、迁移、接口等）。
> - 前端 Vite 有热更新：改 `.vue` / `.css` 保存即生效，浏览器**硬刷新**（macOS `Cmd+Shift+R`，Windows `Ctrl+Shift+R`）即可；改 `vite.config.ts`、`index.html`、`store` 或接口代理时要重启前端。
> - 如果当前服务是用**旧版**脚本启动的（PID 文件记录的是 shell 包装进程），先执行一次 `./deploy/scripts/dev-stop.sh` 做完整清理，再执行 `dev-start.sh`；新脚本已让 PID 文件直接指向真实服务进程。
> - 若提示端口仍被占用：`lsof -nP -iTCP:18000 -sTCP:LISTEN`（前端把 18000 换成 5173）找到 PID 后 `kill <PID>`，再重新启动。

**部署包（单端口 8080，页面与 API 同一进程）**

```bash
cd apitesting-platform-v1.0.0           # 或你的发布包解压目录
./scripts/stop-server.sh                # 按 data/pids/server.pid 停止
./scripts/start-server.sh --port 8080   # 等待 /health 200 后打印访问地址
curl http://127.0.0.1:8080/health
```

部署包里前端是已构建的静态产物，没有热更新：替换代码或改端口后必须按上面方式重启。systemd 托管时用 `sudo systemctl restart apitesting-platform`。

**Docker Compose**

```bash
docker compose restart backend          # 只重启后端
docker compose restart frontend         # 只重启前端
docker compose up -d --build            # 代码或依赖变更后重建并重启
```

### 验证与默认账号

```bash
curl http://127.0.0.1:8080/health    # 应返回 {"code":0,...,"data":{"status":"up"}}
```

默认管理员 `admin` / `admin123456`（首次启动自动创建，**上线前务必修改**）。

### 配置说明

所有敏感配置均通过环境变量注入，模板见 `.env.example`；仓库与发布包内**不含任何真实凭据或目标站点**（默认均为 `example.com` 示例值）。真实链路目标只写在本地 `.env`（已 gitignore、不打包）。

| 环境变量 | 说明 | 默认值 |
|---|---|---|
| `APP_PORT` | 部署包对外端口（页面与 API 共用） | `8080` |
| `BACKEND_PORT` / `FRONTEND_PORT` | 源码开发的后端 / 前端端口 | `18000` / `5173` |
| `ENV` | `local` / `dev` / `prod`；非 local 使用弱默认密钥会拒绝启动 | `local` |
| `DATABASE_URL` | 数据库；生产示例 `postgresql+psycopg://user:pwd@host:5432/mitm_platform` | `sqlite:///./data/platform.db` |
| `SECRET_KEY` / `DEFAULT_ADMIN_PASSWORD` | JWT 签名密钥 / 首次管理员口令，上线必改 | 占位值 / `admin123456` |
| `CAPTURE_API_TOKEN` | 采集上报令牌，需与采集端一致 | 占位值 |
| `ALLOWED_TARGET_HOSTS` | 调试/执行/链路目标白名单，逗号分隔，支持 `.example.com` | 空 |
| `ALLOW_PRIVATE_NETWORK` | 是否允许私网地址 | `false` |
| `BZ_BASE_URL` / `PIPELINE_*` | 链路测试目标站点、登录/业务路径、必带头、token 路径 | `example.com` 示例 |
| `AI_ENABLED` / `AI_BASE_URL` / `AI_API_KEY` / `AI_MODEL` | 可选外部 AI 模型，未配置走离线 | 关闭 |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | 登录令牌有效期（分钟） | `1440` |

完整配置表、采集机部署、备份恢复与排障见 [安装操作手册](deploy/docs/installation-guide.md)。

---

## 七、使用指引（图文）

> 一条典型链路：新建项目与环境 → 录制流量 → 生成接口资产 → 生成用例 → 编排执行 → 看报告。下面的截图均来自脱敏演示库。

### 第 1 步：登录并新建项目 / 环境

打开页面进入登录页；登录后先在「项目管理」新建项目，再到「环境管理」新建环境并填写 Base URL。这是后续录制与执行的前置条件。

![登录页](docs/screenshots/01-login.png)

### 第 2 步：录制真实流量

进入「流量录制 → 新建会话」，填写目标站点并「解析」生成域名白名单，创建后点「启动命令」，把命令复制到采集机执行；被测客户端设置 HTTP 代理并信任 CA 证书，之后的操作会进入「流量管理」。

![流量录制](docs/screenshots/06-capture.png)

### 第 3 步：从接口生成用例

「接口资产」由流量归一化生成；在「测试用例」点「从接口生成」，系统按等价类划分、边界值、判定表、状态转换、场景法、幂等性、契约、鲁棒性、安全、性能 10 类方法论生成最多 36 类候选用例（不满足生成条件的会自动跳过），其中等价类与边界值合计 22 类细分取点：有效类（布尔两值、选填省略）、无效类（格式错误、负数、零值、纯空白、空集合）、经典边界七点、字符串长度 255 / 256、集合单元素、分页首页与单页上限、中文 / emoji / 组合字符等。核对后点「确认预期」才会写入。预期默认「待确认」，避免 AI/规则误判直接入库；每个用例的 `request_config._design` 记录方法论、等价类或边界点、目标参数与设计理由。方法论目录可通过 `GET /api/v1/cases/design-methods` 查看。

![测试用例](docs/screenshots/04-cases.png)

### 第 4 步：一键跑通链路或手工编排

「链路测试」点「运行完整链路」可自动完成录制 → 用例 → 场景/计划 → 执行 → 报告；也可以手工在「业务场景 / 测试计划」编排后从「测试执行」发起。

![链路测试](docs/screenshots/03-pipeline.png)

### 第 5 步：查看报告与导出

「测试报告」汇总通过率、失败排名与趋势，每条执行可导出 HTML / Excel。工作台的统计卡片与「最近执行」可直达对应模块。

![测试报告](docs/screenshots/05-reports.png)

![工作台](docs/screenshots/02-dashboard.png)

---

## 八、二次开发指引

- **新增接口**：在 `backend/app/api/v1` 只做参数校验与响应封装，业务逻辑放 `backend/app/services`；遵循统一响应 `ok/page` 与 SQLAlchemy 2.x 类型标注。
- **扩展执行与断言**：在 `backend/app/executor` 增加断言类型或变量提取规则；断言保持声明式，避免引入自定义脚本。
- **改采集行为**：`mitm_addon` 独立可运行，不依赖后端进程；脱敏规则与缓冲策略均在此模块。
- **换产品做链路测试**：在 `.env` 改 `PIPELINE_*`、`BZ_*`、`ALLOWED_TARGET_HOSTS`；界面文案在「系统设置 → 界面配置」改，均不需要改代码。
- **接入 AI**：配置 `AI_ENABLED=true` 与 `AI_BASE_URL / AI_API_KEY / AI_MODEL`（OpenAI 兼容），未配置时自动离线。
- **验证必做**：后端 `cd backend && ../.venv/bin/python -m pytest tests -q`，前端 `cd frontend && npm run build`，打包 `./deploy/scripts/build-package.sh`。

---

## 九、常见问题

**其他设备访问被拒绝？** 用运行平台那台机器的**网卡 IP**，不要用 `127.0.0.1`；在虚拟机里访问时填宿主机网卡 IP。前端已监听 `0.0.0.0`，macOS 防火墙需放行 node / Python 入站。

**端口被占用？** 部署包用 `./scripts/start-server.sh --port 8081`；源码开发先 `./deploy/scripts/dev-stop.sh` 再 `BACKEND_PORT=18080 FRONTEND_PORT=5273 ./deploy/scripts/dev-start.sh`。

**流量录制没有数据？** 检查客户端代理、HTTPS CA 证书、目标域名白名单，以及采集机能否访问上报地址（启动弹窗里的「验证命令」可自测）。

**调试 / 执行被 403？** 目标地址被 SSRF 策略拦截，把域名加入 `ALLOWED_TARGET_HOSTS`；确需内网目标再设 `ALLOW_PRIVATE_NETWORK=true`。

**登录后又跳回登录页？** 令牌有效期由 `ACCESS_TOKEN_EXPIRE_MINUTES` 控制（默认 1440 分钟）；检查服务器与本机时钟是否偏差过大。

**数据存在哪里？** SQLite 默认在 `data/platform.db`（开发）/ `backend/data/platform.db`（部署包）；PostgreSQL 用 `pg_dump`。采集缓冲在采集机的 `data/capture_buffer.db`。

更多问题见 [安装操作手册](deploy/docs/installation-guide.md#10-故障排查) 与 [用户手册](docs/user-guide.md)。

---

## 十、Linux 部署与运维

部署包已提供完整的 shell 运维脚本，位于解压目录的 `scripts/`：

| 脚本 | 作用 |
|---|---|
| `install.sh` | 生成 `.env`、建虚拟环境、装依赖、数据库迁移并后台启动（幂等） |
| `start-server.sh` | 后台启动，等待 `/health` 200 后打印本机与全部网卡访问地址 |
| `stop-server.sh` | 按 PID 文件停止服务 |
| `serve.sh` | 前台启动，便于 systemd / 容器托管 |

**重启**：发布包前后端共用一个进程，执行 `./scripts/stop-server.sh && ./scripts/start-server.sh`（systemd 托管用 `sudo systemctl restart apitesting-platform`）；源码开发的前后端分别重启见 [六、快速开始 → 重启服务](#六快速开始)。

### systemd 托管（生产推荐）

```ini
# /etc/systemd/system/apitesting-platform.service
[Unit]
Description=APITesting-Platform
After=network.target

[Service]
Type=simple
User=www-data
WorkingDirectory=/opt/apitesting-platform
ExecStart=/opt/apitesting-platform/scripts/serve.sh --port 8080 --host 0.0.0.0
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now apitesting-platform
sudo systemctl status apitesting-platform
journalctl -u apitesting-platform -f      # 查看日志
```

### Nginx 反向代理（可选）

需要域名或 HTTPS 时用 Nginx 转发到单端口服务：

```nginx
server {
    listen 80;
    server_name api-test.example.com;
    client_max_body_size 20m;
    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
}
```

### 备份与迁移

```bash
# SQLite（默认）：data/ 即全部业务数据与采集缓冲
tar czf platform-data-$(date +%F).tar.gz data/ backend/data/

# PostgreSQL
docker compose exec -T postgres pg_dump -U postgres -Fc mitm_platform > backup_$(date +%F).dump
```

迁移时把代码目录与 `data/` 一起拷到新机器，重新执行 `install.sh` 即可。`.env` 含密钥，请单独安全保管，不要随代码分发。

---

## 十一、打包、校验与升级

- **打包**：`./deploy/scripts/build-package.sh`。版本号读自 `backend/VERSION.txt`，产物为 `deploy/release/APITesting-Platform v<版本>.tar.gz`。前端无变化时可用 `--skip-frontend` 复用已有 `frontend/dist`。
- **白名单**：只含 `backend/`、`frontend/dist/`、`mitm_addon/`、`scripts/` 四个运维脚本、`deploy/requirements.txt`、`docs/`、`README.md`、`LICENSE`、`.env.example`、`docker-compose.yml` 与包内 `README.txt`。打包脚本会二次扫描，发现数据库 / 日志 / 密钥 / `.env` / 内部文档立即失败。
- **校验**：`deploy/release/SHA256SUMS.txt` 列出所有交付包校验和，目标机执行 `shasum -a 256 -c SHA256SUMS.txt`（macOS / Linux）核对；单包同名 `.sha256` 也可单独校验。
- **升级**：解压新包覆盖代码目录，保留原 `.env` 与 `data/`（升级不覆盖运行数据），执行 `./scripts/install.sh`；它检测到已有 `.env` 会保留，只补做依赖与迁移。源码部署用 `git pull` 后重启服务。
- **数据不丢失**：代码与数据物理分离，`data/`、`.env`、密钥均不进包、不入库，升级与分发都不会触碰已有业务数据。

---

## 十二、路线图（Roadmap）

- 更多断言类型与响应校验能力
- 报告模板与导出格式扩展
- AI 生成用例候选的质量提升与人工确认流程优化
- 多租户与权限粒度细化
- CI 集成与定时回归
- 采集插件的更多客户端形态

欢迎提 Issue 与 PR 一起完善。

---

## 十三、许可证与声明

- 本项目采用 **MIT** 协议，详见 `LICENSE`。
- 功能截图为脱敏演示数据，不含真实业务接口、凭据或执行记录。
- 所有密钥、口令与令牌均通过环境变量注入，仓库内不含真实凭据；上线前请修改默认管理员密码、JWT 密钥与采集令牌。
- 链路测试仅用于**已授权**的目标站点，请自行遵守目标系统的使用规范。

---

## 十四、如何支持这个项目

如果这个项目对你有帮助，欢迎：

- ⭐ 点个 Star（这是开源项目最大的动力）
- 🐛 提交 Issue 反馈问题或建议
- 🔀 提交 PR 共建功能
- 📣 分享给需要的朋友 / 团队
