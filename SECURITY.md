# 安全策略

本项目用于**对自有/已授权系统**做接口自动化测试。请勿用它扫描、探测或压测未授权的第三方站点；`ALLOWED_TARGET_HOSTS` 白名单既是功能配置，也是授权边界。

## 已落实的防护

| 类别 | 措施 | 实现位置 |
|---|---|---|
| SQL 注入 | 全量 SQLAlchemy 2.x 参数化查询；排序/筛选字段按模型列白名单；LIKE 通配符转义；无原生 SQL 拼接 | `repositories/base.py`、`core/safe.py`、`api/deps.py` |
| XSS | 前端统一文本插值，无 `v-html`/`innerHTML`；HTML 报告全字段 `html.escape`；导出 HTML 带 `sandbox` CSP | `frontend/src/views/`、`api/v1/reports.py` |
| 导出注入 | Excel 公式/DDE 注入中和；`Content-Disposition` 文件名清洗 | `core/safe.py`、`api/v1/reports.py` |
| SSRF | 仅 http/https；拒绝 userinfo、云元数据、受限 IP；白名单授权；禁用自动重定向 | `core/ssrf.py`、`services/debug_service.py` |
| 认证 | JWT(HS256) + PBKDF2-SHA256 210k 加盐；RBAC 三级角色；采集令牌常量时间比较；登录失败限流 | `core/security.py`、`api/v1/auth.py` |
| 越权 | 写操作/外发调试统一 `require_editor`；用户与审计日志 `require_admin` | `api/v1/*` |
| 信息泄露 | 异常处理器不再回显 SQL/堆栈；日志与审计递归脱敏；公开接口不返回密钥 | `core/errors.py`、`core/logging.py` |
| CORS / 响应头 | 通配来源时不允许携带凭据；`nosniff`、`DENY`、`no-referrer`、带令牌响应 `no-store` | `app/main.py`、`app/config.py` |
| 凭据 | 无硬编码凭据；生产环境弱默认密钥/口令/令牌拒绝启动 | `app/config.py`、`.env.example` |

`backend/tests/test_security.py` 是上述防护的可执行回归验收（SQL 注入、XSS、公式注入、SSRF、越权、限流、弱配置）。

## 部署前必做

1. 生成强随机 `SECRET_KEY`（如 `python -c "import secrets;print(secrets.token_urlsafe(48))"`）。
2. 修改 `DEFAULT_ADMIN_PASSWORD`、`CAPTURE_API_TOKEN`、`POSTGRES_PASSWORD`。
3. 把 `CORS_ORIGINS` 从 `*` 收紧为具体域名；`ALLOWED_TARGET_HOSTS` 只列已授权目标。
4. 演示账号（`demo_account` / `demo_password`）会随 `/system/branding` **公开返回**，只能填演示凭据；服务端已拒绝填入任何平台用户的真实口令。
5. 全站走 HTTPS；不要在没有 TLS 的公网上暴露 `/docs`。

## 已知取舍

- JWT 存于 `localStorage`（便于纯前端部署），因此 XSS 一旦发生可导致令牌泄露；已通过无 `v-html`、CSP 与输出转义降低 XSS 面。若需更高安全等级，应改为 `HttpOnly` Cookie + CSRF Token。
- 登录限流为单进程内存实现；多实例部署需换成 Redis 等共享存储。
- 白名单域名由部署方的 DNS 解析负责，未做 IP pinning（DNS rebinding 的理论风险）；禁止自动跟随重定向已阻断最常见的绕过路径。
- Redis 异步任务队列尚未接入，Compose 中不再部署未使用的 Redis 服务。

## 报告漏洞

请通过 GitHub Issues 或私有渠道提交复现步骤与影响范围，不要公开披露未修复的漏洞。
