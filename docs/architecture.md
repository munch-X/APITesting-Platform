# 架构设计文档

## 1. 总体分层

```
┌──────────────────────── 客户端层 ─────────────────────────┐
│ Web / Android / iOS / 微信小程序 / H5                     │
└───────────────────────────┬───────────────────────────────┘
                            │ HTTP/HTTPS（经代理）
┌───────────────────────────▼───────────────────────────────┐
│ 采集层：mitmdump + capture addon（独立进程）               │
│  - 过滤（域名黑白名单/方法/静态资源）                       │
│  - 解析（JSON/Form/Query/Path/Multipart/XML/WS）           │
│  - 脱敏（密码/Token/Cookie/身份证…）                       │
│  - 本地 SQLite 队列（WAL + 幂等 + 指数退避 + 死信）        │
└───────────────────────────┬───────────────────────────────┘
                            │ X-Capture-Token 批量上报
┌───────────────────────────▼───────────────────────────────┐
│ 服务层：FastAPI                                            │
│  api/v1(路由) → services(业务) → repositories(数据访问)    │
│  core: 安全/SSRF/异常/日志/配置   executor: 断言/执行      │
│  ai: 可插拔 AI 提供方（AI_ENABLED=false 时完全离线）       │
└───────────────────────────┬───────────────────────────────┘
                            │ SQLAlchemy 2.x / Alembic
┌───────────────────────────▼───────────────────────────────┐
│ 数据层：PostgreSQL 16（生产） / SQLite（本地与单测）        │
│  21 张业务表，四层数据模型彻底分离（含运行日志 system_logs） │
└────────────────────────────────────────────────────────────┘
```

## 2. 关键链路

### 2.1 录制上报链路
1. `capture.py` 的 `request()` 解析请求、脱敏、生成 `flow_id`（幂等键），以 `ready=0` 入本地队列。
2. `response()` 用同一 `flow_id` 调用 `upsert()` 补齐响应并置 `ready=1`。
3. `Uploader` 后台线程每 2 秒领取一批（`BEGIN IMMEDIATE` 原子领取，标为 `inflight`）。
4. 成功 `ack` 删除；网络/5xx 调用 `fail()` 按 `min(base*2^n, cap)` + 抖动退避；超过重试上限转入 `dead_letters`。
5. 后端 `POST /capture/flows/batch` 用 `X-Capture-Token` 鉴权，按 `flow_id` 幂等入库，同一事务内创建/更新接口资产、参数与结构快照。

### 2.2 接口资产归一化
- 指纹：`SHA256(项目ID | Method | Host | 规范化Path)`，Query 参数不参与。
- 动态路径：保守识别纯数字 / UUID / 16~64 位十六进制段；其它英文段保持原样。人工审核通过 `review-path` 修正模板，并检测指纹冲突。
- 必填：`required_inferred` 恒为抓包推断，`required_confirmed=None` 表示待人工确认。

### 2.3 执行链路
```
用例/场景/套件 → execute() → 创建 TestExecution(running)
 → 逐条 _execute_request() → debug_service.send()（SSRF 校验 + 变量替换）
 → assertions.evaluate()（声明式断言）
 → extract_variables()（JSONPath/Header/正则）→ 写入上下文供后续步骤关联
 → ExecutionResult 逐条提交 → _finalize() 统计通过率、平均/P95、状态
```
- 单条用例异常不会中断整批执行，错误与日志分别落入 `execution_results` / `execution_logs`。
- 禁止 `python/script/eval` 等任意代码断言类型。

## 3. 模块边界与原则
- **路由层不写业务逻辑**：只做参数校验、调用 service、封装统一响应。
- **服务层不直接拼 SQL**：通过 `CRUDBase` 做分页/筛选/排序/软删除。
- **采集插件与后端解耦**：插件仅依赖标准库 + mitmproxy API，通过 HTTP 上报；后端不可用时本地队列兜底。
- **AI 独立扩展**：默认离线；配置外部模型失败时自动回退本地引擎；所有 AI 产出需人工审核。

## 4. 安全设计
| 风险 | 措施 |
|---|---|
| 凭据泄漏 | PBKDF2 加盐；敏感字段脱敏；运行日志默认落库且写前打码（密码/Token 等赋值）；`/system/config` 不返回密钥 |
| SSRF | 白名单 + DNS 解析校验 + 禁跟随重定向 + 元数据地址拦截 |
| SQL 注入 | SQLAlchemy ORM 参数化；筛选字段白名单（只取模型已有属性） |
| 任意代码执行 | 断言类型白名单；拒绝用户 Python 代码 |
| 越权 | Bearer JWT + viewer/editor/admin 三级角色；采集接口独立令牌 |
| 大 Body / 二进制 | `MAX_BODY_SIZE` 截断；二进制标记并支持附件表 |
| 数据可靠性 | 本地队列 + 幂等键 + 指数退避 + 死信队列；执行结果逐条持久化 |

## 5. 技术选型说明
- 后端采用同步 SQLAlchemy 2.x + FastAPI 线程池执行，简化事务边界，便于 SQLite/PostgreSQL 双 dialect 支持。
- 断言使用 `jsonpath-ng`；报告使用 `Jinja2` 风格字符串模板（HTML）与 `openpyxl`（Excel）。
- 前端 Vue3 组合式 API + Pinia + Element Plus + ECharts，Vite 代理开发 API。
