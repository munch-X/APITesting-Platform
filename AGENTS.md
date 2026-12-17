# AGENTS.md

本文件面向参与本仓库的编码 Agent 与人工开发者，统一协作约定。
APIForge 采用多 Agent 协作开发模式：需求拆解、后端、前端、测试、文档由不同助手分工参与，所有产出均需人工审核后合并。

## 通用约定

- 语种：界面文案、注释、提交说明使用简体中文；代码标识符与配置键名使用英文。
- 配置优先：产品名、Logo、登录文案等均从 `settings` / `/system/branding` 读取，不在页面写死。
- 安全底线：不提交 `.env`、真实凭据、`*.db`、日志；原生 SQL 用参数绑定；外发请求走 SSRF 白名单。
- 验证必做：后端 `pytest tests -q`，前端 `npm run build`，部署包 `./scripts/build-package.sh`。

## 目录职责

| 路径 | 说明 |
| --- | --- |
| `backend/app/api/v1` | FastAPI 路由，只做参数校验与响应封装 |
| `backend/app/services` | 业务逻辑，不直接处理 HTTP 细节 |
| `backend/app/executor` | 用例执行、断言与变量提取 |
| `backend/app/core` | 安全、异常、响应、SSRF、日志等横切能力 |
| `frontend/src/views` | 页面组件，文案统一走 `ui.branding` |
| `mitm_addon` | 采集插件，独立可运行，不依赖后端服务进程 |
| `scripts` | 开发启动、打包与部署脚本，端口均可通过环境变量覆盖 |

## 多 Agent 适配提示

| Agent | 建议关注点 |
| --- | --- |
| Claude Code | 跨模块重构前先读 `docs/architecture.md`，改动后补对应测试 |
| GitHub Copilot | 补全路由/模型时遵循 SQLAlchemy 2.x 类型标注与统一响应 `ok/page` |
| Cursor | 前端改动优先核对 `stores/ui.ts` 的 branding 字段，勿新增写死文案 |
| Gemini CLI | 文档与 README 更新需与 `docs/deployment.md` 的端口/包名保持一致 |
| Codex CLI | 执行脚本改动需通过 `bash -n`，并通过 `dev-status.sh` 做端到端探活 |
| Cline | 安全相关改动必须同步 `tests/test_security.py` 与 `SECURITY.md` |

## 提交规范

- 提交前确认工作树无 `.env`、`internal/`、数据库或日志产物：`git status --short`。
- 提交信息用 `feat/fix/docs/chore/refactor/security` 前缀，简要说明影响范围。
- 涉及品牌与部署包名的改动，需同步 `config.py`、`system.py`、`ui.ts`、`README.md`、`.env.example`、`build-package.sh`。
