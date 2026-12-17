# Apiloop · 接口自动化测试平台

Apiloop 是一套把真实业务流量变成可回归接口用例的自动化测试平台：**录制 → 接口资产 → 调试 → 用例 → 场景/计划 → 执行 → 报告**。
支持 Web、Android、iOS、微信小程序、H5 等应用端，界面全中文。产品名、Logo 文案、登录页文案均可在「系统设置 → 界面配置」中随时修改，不写死在代码里。

---

## 1. 启动与访问

### 方式一：源码一键启动（本地开发）

```bash
cd <项目目录>
./scripts/dev-start.sh     # 启动 PostgreSQL + 后端 + 前端，可重复执行
./scripts/dev-status.sh    # 查看端口 / 健康检查 / 登录 / 数据库状态
./scripts/dev-stop.sh      # 停止
```

- 页面地址：`http://127.0.0.1:5173`（其他设备访问见第 4 节）
- 接口文档：`http://127.0.0.1:18000/docs`
- 默认管理员：`admin` / `admin123456`（首次启动自动创建，生产务必修改）
- 改端口：`./scripts/dev-stop.sh` 后 `BACKEND_PORT=18080 FRONTEND_PORT=5273 ./scripts/dev-start.sh`

### 方式二：tar.gz 部署包（单端口，端口可改）

```bash
# ① 开发机打包（自动构建前端，生成 dist）
./scripts/build-package.sh
# 产物：release/apiloop-<时间戳>.tar.gz   拷到目标服务器

# ② 目标服务器
tar -xzf apiloop-202612171600.tar.gz
cd apiloop-202612171600
./scripts/install.sh --port 8080     # 建虚拟环境、装依赖、数据库迁移、启动
```

- 页面与 API **共用同一个端口**：`http://<服务器IP>:8080`
- 换端口：`--port 9090`，或改 `.env` 的 `APP_PORT=9090` 后执行 `./scripts/start-server.sh`
- 日常命令：`./scripts/start-server.sh`（后台启动）、`./scripts/stop-server.sh`（停止）
- 目标机只需 Python 3.12+，**不需要 Node**（前端已打成静态文件由后端托管）
- 默认 SQLite 开箱即用；生产环境修改 `.env`：`DATABASE_URL`（PostgreSQL）、`ENV=prod`、`SECRET_KEY`、`DEFAULT_ADMIN_PASSWORD`、`CAPTURE_API_TOKEN`

---

## 2. 系统操作指南

左侧菜单顺序：
**工作台 · 项目管理 · 环境管理 · 流量录制 · 流量管理 · 接口资产 · 接口调试 · 链路测试 · 测试用例 · 业务场景 · 测试计划 · 测试执行 · 测试报告 · AI测试助手 · 系统管理**

### 2.1 登录与工作台

1. 打开页面进入登录页，输入账号密码登录。
2. 管理员在「系统管理 → 界面配置」同时填写了「演示账号」与「演示账号密码」时，登录页会显示一键填入入口，否则隐藏。
3. «工作台» 常驻侧边栏顶部：统计卡片点击直达对应模块，「最近执行」点击直达该次测试报告。

### 2.2 项目管理 / 环境管理

| 步骤 | 页面 | 操作 |
|---|---|---|
| 1 | 项目管理 | 「新建项目」：项目编码（字母/数字/下划线）、项目名称、负责人、描述 |
| 2 | 环境管理 | 「新建环境」：所属项目、环境名称、Base URL、类型、变量(JSON)、设为默认 |

环境变量在「环境管理」行内维护（如 `baseUrl`、账号变量），执行与调试时会注入。

### 2.3 流量录制（抓真实接口）

1. 进入 **流量录制** → 「新建会话」：
   - 目标站点填完整地址（如 `https://your-site.com/`），点「解析」自动生成目标域名白名单
   - 代理端口留空则自动分配（如 `18899`）
2. 点「创建」，再点「启动命令」：复制命令到采集机执行（启动 mitmdump 并加载采集插件，弹窗里包含上报地址与验证命令）
3. 被测浏览器/客户端设置 HTTP 代理：`http://<采集机IP>:<代理端口>`；HTTPS 需信任 mitmproxy CA 证书
4. 在被测页面正常操作，请求会进入采集插件 → 后台上报 → 页面「流量管理」可查

> 采集插件先写入采集机本地 SQLite 队列，后端短暂不可达会指数退避补传，重启不丢流量。

### 2.4 流量管理

- 列表展示方法、URL、状态码、耗时、采集时间、脱敏标记。
- 操作列图标按钮（悬浮显示名称）：**查看详情**（请求/响应头、Body、脱敏字段）、**重解析为接口资产**、**删除**。
- Authorization、Cookie、password 等敏感字段在入库前已脱敏。

### 2.5 接口资产

- 由流量归一化生成接口，如 `POST /web-smp/user/login/in`、`GET /v1/items/{id}`。
- 数字、UUID、长十六进制段会被标为动态路径候选，人工点「修正路径模板」→「保存并校验指纹冲突」。
- 参数必填为**推断值**，可人工确认；支持「导出 JSON」「生成用例」。

### 2.6 接口调试

1. 左侧选择一条**已录制的接口资产**，右侧自动带出真实请求的 Method / URL / Headers / Query / Body 模板（敏感值替换为 `{{token}}`、`{{BZ_PASSWORD}}` 等占位符）。
2. 在「运行变量(JSON)」填入真实值，点「发送」查看实际响应。
3. 需要沉淀时勾选「同时录制到接口资产」，或点「保存为用例」。

> 调试请求受白名单限制：目标域名需在 `.env` 的 `ALLOWED_TARGET_HOSTS` 中；内网地址默认禁止（`ALLOW_PRIVATE_NETWORK` 可放开）。

### 2.7 链路测试（一键跑通闭环）

1. 打开 **链路测试**，确认目标站点、登录接口、业务接口（来自运行配置，可在 `.env` 用 `PIPELINE_*` 修改）。
2. 填写用户名 / 密码（留空则使用后端 `.env` 的 `BZ_USER` / `BZ_PASSWORD`）。
3. 点击 **「仅录制登录接口」** 只采集登录；点击 **「运行完整链路」** 自动完成：
   `记录登录 → 提取 token → 记录业务接口 → 生成 12 条链路用例 → 编排场景/计划 → 执行 → 生成报告`
4. 结果区可分别查看：链路用例、业务场景、测试执行、测试报告、历史执行。

> 链路凭据只在本次运行内存中使用，不写入用例、环境变量、流量或日志。

### 2.8 测试用例

- **「从接口生成」**：选接口生成 9 类候选（正向、缺必填、错误值、鉴权、结构校验等），预期结果默认 **待确认**，需人工核对后点「确认预期」。
- **「新建用例」**：手工填写方法、路径、请求配置、断言规则（状态码、JSON 路径、包含等声明式断言，不支持自定义脚本）。
- 用例可设优先级、启用状态。

### 2.9 业务场景 / 测试计划

- **业务场景**：多步骤编排，步骤间支持参数提取与关联（如登录提取 `data.token` 带入后续步骤），按依赖顺序执行。
- **测试计划**：把多条用例组合成套件并绑定执行环境，统一发起批量执行。

### 2.10 测试执行

1. 进入 **测试执行** → 选择执行环境、用例 / 场景 / 测试计划 →「发起执行」或「开始执行」。
2. 执行明细展开可看每条用例的请求摘要、响应摘要、耗时、断言明细与失败原因；顶部显示总数、通过、失败、平均 / P95 耗时。
3. 支持查看执行日志（logs）。

### 2.11 测试报告

- 汇总执行总数、通过率、响应时间、失败排名、执行趋势与接口维度统计。
- 每条执行可 **导出 HTML / Excel** 报告（文件名已清洗，Excel 公式已中和）。
- 页面与导出报告中的时间统一为 `YYYY-MM-DD HH:mm:ss`。

### 2.12 AI测试助手

- 「分析接口」「生成用例候选」产出均为**建议**，需人工勾选确认后才会写入用例/资产，预期保持「待确认」。
- 未配置外部模型时走离线启发式；在 `.env` 配置 `AI_ENABLED=true` 与 `AI_BASE_URL / AI_API_KEY / AI_MODEL` 可接入 OpenAI 兼容模型。

### 2.13 系统管理（管理员）

| 标签页 | 作用 |
|---|---|
| 运行配置 | 只读查看当前关键配置（含链路目标），排障用 |
| 用户管理 | 新建用户、调整角色、启用/禁用 |
| 审计日志 | 查看关键操作记录，可按动作、操作者筛选 |
| 界面配置 | 平台名称、左上角主/副文案、Logo 文字、登录页标题/副标题/提示、演示账号文案与账号密码、填入入口文案、页脚文案；保存即生效 |
| 关于 | 版本与技术栈 |

**换产品不改代码**：界面文案在「界面配置」改；链路目标站点、接口路径、必带头、token 取值路径、白名单在 `.env` 改（见第 3 节 `PIPELINE_*`、`BZ_*`、`ALLOWED_TARGET_HOSTS`）。

---

## 3. 配置速查（`.env`，模板见 `.env.example`）

### 端口与运行

| 变量 | 默认 | 说明 |
|---|---|---|
| `APP_PORT` | `8080` | tar.gz 单端口部署的对外端口（`install.sh --port` 会写回此项） |
| `BACKEND_PORT` | `18000` | 仅本地开发脚本使用的后端端口 |
| `FRONTEND_PORT` | `5173` | 仅本地开发脚本使用的前端 Vite 端口 |
| `ENV` | `local` | `local` / `dev` / `prod`；非 local 使用弱默认密钥/口令会拒绝启动 |
| `DATABASE_URL` | `sqlite:///./data/platform.db` | 生产示例：`postgresql+psycopg://postgres:密码@主机:5432/mitm_platform` |
| `SECRET_KEY` | 占位值 | JWT 签名密钥，生产必须换随机值 |
| `DEFAULT_ADMIN_USERNAME` / `DEFAULT_ADMIN_PASSWORD` | `admin` / `admin123456` | 首次启动创建的管理员 |
| `CAPTURE_API_TOKEN` | 占位值 | 采集插件上报令牌，需与采集端一致 |
| `CAPTURE_API_BASE` | 留空 | 留空自动按请求地址推导（适配任意端口/局域网） |

### 调试与链路（换产品时改这里）

| 变量 | 说明 |
|---|---|
| `ALLOWED_TARGET_HOSTS` | 允许调试/执行/链路访问的域名，逗号分隔，支持 `.example.com` |
| `ALLOW_PRIVATE_NETWORK` | 默认 `false`；确实需要访问内网目标时设为 `true` |
| `BZ_BASE_URL` / `BZ_USER` / `BZ_PASSWORD` | 链路测试的目标站点与默认凭据（也可只在页面填写） |
| `PIPELINE_TARGET_NAME` / `PIPELINE_LOGIN_PATH` / `PIPELINE_BIZ_PATH` / `PIPELINE_BIZ_HEADERS` / `PIPELINE_TOKEN_PATH` | 链路目标名称、登录与业务接口路径、业务必带头、token 取值路径 |
| `AI_ENABLED` / `AI_PROVIDER` / `AI_BASE_URL` / `AI_API_KEY` / `AI_MODEL` | 外部 AI 模型（可选） |

其他：`CORS_ORIGINS`（默认 `*`）、`CORS_ALLOW_CREDENTIALS`（通配来源时必须为 `false`）、`DB_POOL_*`（PostgreSQL 连接池）、`ACCESS_TOKEN_EXPIRE_MINUTES`。

---

## 4. 常见问题

**Q：`http://127.0.0.1:5173` 能开，用 `http://192.168.x.x:5173` 提示 `ERR_CONNECTION_REFUSED`？**
- `127.0.0.1` 只能本机访问；其他设备必须用**运行平台那台机器的网卡 IP**（`dev-start.sh` 结束时会列出全部可用地址，也可 `ifconfig` 查看）。
- **在虚拟机里访问时**，请填宿主机 IP（VMware 桥接网关一般是 `192.168.248.1` 这类宿主机侧地址）。若填成虚拟机自己的 IP（如 `192.168.248.129`），请求会打到虚拟机自身，自然被拒绝。
- 前端 Vite 已监听 `0.0.0.0`，且 Host 白名单自动包含本机各网卡 IP；用自定义域名访问时设 `VITE_ALLOWED_HOSTS=your.domain`。
- macOS 防火墙若开启，请允许 `node` / Python 接受入站连接。

**Q：页面返回 500，内容是 `execution capability 已过期` / `validateBrokerHandshakeResponse`？**
本地运行环境的执行握手过期，重新执行 `./scripts/dev-start.sh` 会自动检测并重启前端。

**Q：端口被占用（Address already in use）？**
- 本地开发：`./scripts/dev-stop.sh` 后换端口启动，如 `BACKEND_PORT=18080 FRONTEND_PORT=5273 ./scripts/dev-start.sh`
- 部署包：`./scripts/start-server.sh --port 8081` 或改 `.env` 的 `APP_PORT`

**Q：流量录制没有数据？**
检查：客户端代理是否指向采集机端口、HTTPS 是否信任 CA、目标域名是否在白名单、采集机能否访问后端上报地址（弹窗里「验证命令」可直接自测）。

**Q：登录后又跳回登录页 / 提示登录已过期？**
令牌有效期由 `ACCESS_TOKEN_EXPIRE_MINUTES` 控制（默认 1440 分钟）；检查服务器时间是否准确、本机时钟是否偏差过大。

**Q：登录页没有演示账号按钮？**
「界面配置」里「演示账号」与「演示账号密码」必须**同时**填写才会显示；且演示口令不得与任何真实用户口令相同。

**Q：数据存在哪里？如何备份？**
SQLite 默认在 `data/platform.db`（开发）/ `backend/data/platform.db`（部署包）；PostgreSQL 用 `pg_dump`。采集缓冲在采集机的 `data/capture_buffer.db`。

---

## 5. 开发者参考

```bash
# 后端测试（SQLite 隔离库；46 项）
cd backend && ../.venv/bin/python -m pytest tests -q

# 前端类型检查 + 构建
cd frontend && npm run build

# 打包部署（自动执行 npm run build）
./scripts/build-package.sh
```

目录：

```
backend/        FastAPI 后端（api/v1、services、executor、db、migrations、tests）
frontend/       Vue3 + TS + Element Plus 前端
mitm_addon/     mitmproxy 采集插件（流量解析、脱敏、SQLite 缓冲、批量上报）
scripts/        dev-start/dev-status/dev-stop + install/serve/start-server/stop-server/build-package
docs/           架构 / 数据库 / 接口 / 部署 / 用户手册 / 验收报告
```

更多文档：[架构](docs/architecture.md) · [数据库](docs/database.md) · [接口](docs/api.md) · [部署手册](docs/deployment.md) · [用户手册](docs/user-guide.md) · [安全策略](SECURITY.md)
