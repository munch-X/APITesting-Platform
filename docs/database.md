# 数据库设计文档

## 1. 数据分层

| 层 | 表 | 职责 |
|---|---|---|
| 组织 | `projects`, `environments`, `applications`, `users`, `variables` | 项目/环境/应用端/账号/变量 |
| 原始流量 | `capture_sessions`, `http_flows`, `flow_attachments` | 不可变采集记录与二进制附件 |
| 接口资产 | `api_endpoints`, `api_parameters`, `api_schemas` | 归一化后的接口、参数、结构快照 |
| 测试设计 | `business_scenarios`, `scenario_steps`, `test_suites`, `test_cases` | 场景、步骤、套件、用例 |
| 运行记录 | `test_executions`, `execution_results`, `execution_logs` | 执行汇总、逐用例结果、日志 |
| 审计 | `audit_logs` | 谁在何时做了什么（不软删） |
| 运行日志 | `system_logs` | 平台运行日志默认落库，级别/来源/内容/上下文，按保留期清理 |

四层之间通过外键关联：`http_flows.endpoint_id → api_endpoints.id`、`test_cases.endpoint_id → api_endpoints.id`、`execution_results.case_id → test_cases.id`。原始流量不因接口资产删除而丢失（外键 `SET NULL`）。

## 2. 关键约束

- 统一主键：`BigInteger` 自增 `id`。
- 时间戳：`created_at` / `updated_at`，默认数据库当前时间。
- 软删除：`is_deleted` 默认 `false`，所有业务查询显式过滤。
- 唯一约束：
  - `projects.code`
  - `environments(project_id, name)`
  - `applications(project_id, name)`
  - `api_endpoints.fingerprint` 与 `(project_id, method, host, path_template)`
  - `api_parameters(endpoint_id, location, name)`
  - `http_flows.flow_id`、`(capture_id, client_id)`
  - `test_cases(project_id, case_no)`
  - `variables(scope, ref_id, name)`
- 索引：按时间、项目、状态、接口、执行 ID 建立复合或单列索引。

## 3. 完整 DDL

由 SQLAlchemy 元数据生成（与模型同源，避免漂移）：

- `docs/schema_postgresql.sql`（生产，PostgreSQL 16）
- `docs/schema_sqlite.sql`（本地/单测）

重新生成：

```bash
cd backend
../.venv/bin/python scripts/dump_schema.py --dialect postgresql > ../docs/schema_postgresql.sql
../.venv/bin/python scripts/dump_schema.py --dialect sqlite > ../docs/schema_sqlite.sql
```

## 4. 迁移

- `migrations/versions/0001_initial.py` 为基线迁移，使用 `Base.metadata.create_all/checkfirst` 创建初始业务表；`0003_system_settings` 增加界面配置表，`0004_system_logs` 增加运行日志表，当前共 21 张业务表。
- 后续变更使用 `alembic revision --autogenerate -m "描述"` 生成增量脚本。
- `migrations/env.py` 从 `DATABASE_URL` 环境变量读取连接串（优先于 ini 默认值）。

```bash
cd backend
DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/mitm_platform alembic upgrade head
```

## 5. 保留与归档策略

- 流量：默认保留 90 天（可按项目配置），超期由运维任务按 `created_at` 归档后软删除。
- 执行记录：保留 180 天；`execution_results` 与 `execution_logs` 随执行记录级联删除。
- 审计日志：保留 365 天，不软删。
- 运行日志：默认 7 天（`LOG_RETENTION_DAYS`），启动与「系统管理 → 运行日志」的清理按钮共用同一实现；不软删。
- 备份：PostgreSQL 使用 `pg_dump -Fc` 每日全量备份并保留 14 天；恢复用 `pg_restore`。SQLite 开发库可直接复制文件。

## 6. 连接池（阶段一要求）

`db/base.py::_engine_kwargs` 按方言构造引擎：

- **PostgreSQL**：显式 `QueuePool`，`pool_pre_ping=True`，参数由环境变量驱动 —— `DB_POOL_SIZE=10`、`DB_MAX_OVERFLOW=20`、`DB_POOL_RECYCLE=1800`、`DB_POOL_TIMEOUT=30`，libpq `connect_timeout` 由 `DB_CONNECT_TIMEOUT=10` 设置。
- **SQLite**：`check_same_thread=False`，内存库使用 `StaticPool`，不启用上述池参数。
- **Alembic**：迁移使用 `NullPool` 短连接，PostgreSQL 下同样注入 `connect_timeout`，避免不可达时长时间挂起。

实机验收（PostgreSQL 16.16）：`engine.pool` 为 `QueuePool size=10 max_overflow=20 recycle=1800 timeout=30`；`TEST_DATABASE_URL` 指向该库时 50 项自动化测试全部通过。

## 7. 注意事项

- SQLite 下 `BigInteger` 主键通过 `with_variant(Integer, "sqlite")` 才能自增。
- `ALLOWED_TARGET_HOSTS` / `CORS_ORIGINS` 支持逗号分隔或 JSON 数组，配置层统一归一化。
- 敏感字段（环境变量中的 token、变量表中的 `is_secret`）在前端展示时必须掩码。
