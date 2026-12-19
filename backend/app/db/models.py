"""全量数据模型。

数据分层原则：
  raw traffic (capture_sessions / http_flows)
  → normalized assets (api_endpoints / api_parameters / api_schemas)
  → design (business_scenarios / test_cases)
  → runtime (test_executions / execution_results / execution_logs)
每一层都是独立表，通过外键关联，绝不混用。
"""
from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, PKMixin, SoftDeleteMixin, TimestampMixin


class User(Base, PKMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "users"
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="viewer", nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_login_at = mapped_column(DateTime, nullable=True)


class Project(Base, PKMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "projects"
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    owner: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False, index=True)

    environments: Mapped[list[Environment]] = relationship(back_populates="project", cascade="all, delete-orphan")
    applications: Mapped[list[Application]] = relationship(back_populates="project", cascade="all, delete-orphan")
    endpoints: Mapped[list[ApiEndpoint]] = relationship(back_populates="project", cascade="all, delete-orphan")
    scenarios: Mapped[list[BusinessScenario]] = relationship(back_populates="project", cascade="all, delete-orphan")


class Environment(Base, PKMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "environments"
    __table_args__ = (UniqueConstraint("project_id", "name", name="uq_env_project_name"),)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    base_url: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    variables: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)  # 环境变量 / Token

    project: Mapped[Project] = relationship(back_populates="environments")


class Application(Base, PKMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "applications"
    __table_args__ = (UniqueConstraint("project_id", "name", name="uq_app_project_name"),)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    app_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # web/android/ios/miniapp/h5/other
    package_name: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)

    project: Mapped[Project] = relationship(back_populates="applications")


class CaptureSession(Base, PKMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "capture_sessions"
    __table_args__ = (Index("ix_capture_status_created", "status", "created_at"),)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True)
    application_id: Mapped[int | None] = mapped_column(ForeignKey("applications.id", ondelete="SET NULL"), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(32), default="created", nullable=False, index=True)  # created/running/stopped/error
    # 客户端实际连接的代理地址（不是 mitmdump 的监听地址 0.0.0.0）
    proxy_host: Mapped[str] = mapped_column(String(64), default="127.0.0.1", nullable=False)
    proxy_port: Mapped[int] = mapped_column(Integer, default=8888, nullable=False)
    listen_port: Mapped[int] = mapped_column(Integer, default=8888, nullable=False)
    capture_id: Mapped[str] = mapped_column(String(64), default="", nullable=False, index=True)  # 插件侧标识
    started_at = mapped_column(DateTime, nullable=True)
    stopped_at = mapped_column(DateTime, nullable=True)
    flow_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    config: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)  # 过滤规则等

    flows: Mapped[list[HttpFlow]] = relationship(back_populates="session", cascade="all, delete-orphan")


class HttpFlow(Base, PKMixin, TimestampMixin, SoftDeleteMixin):
    """原始流量：一次真实 HTTP 交互的不可变记录。"""
    __tablename__ = "http_flows"
    __table_args__ = (
        # 幂等由 flow_id（unique）保证；同一录制会话下允许多条流量。
        # 早期误用 (capture_id, client_id) 做唯一键，client_id 为空时会导致会话只存 1 条。
        Index("ix_flow_capture_flow", "capture_id", "flow_id"),
        Index("ix_flow_project_time", "project_id", "created_at"),
        Index("ix_flow_endpoint", "endpoint_id"),
    )
    flow_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)  # 幂等标识
    client_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    capture_id: Mapped[str] = mapped_column(String(64), default="", nullable=False, index=True)
    session_id: Mapped[int | None] = mapped_column(ForeignKey("capture_sessions.id", ondelete="SET NULL"), nullable=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True)
    application_id: Mapped[int | None] = mapped_column(ForeignKey("applications.id", ondelete="SET NULL"), nullable=True)
    endpoint_id: Mapped[int | None] = mapped_column(ForeignKey("api_endpoints.id", ondelete="SET NULL"), nullable=True)

    method: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    host: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    path: Mapped[str] = mapped_column(Text, nullable=False)
    query: Mapped[str] = mapped_column(Text, default="", nullable=False)
    http_version: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    protocol: Mapped[str] = mapped_column(String(16), default="http", nullable=False)  # http/https/ws/wss
    content_type: Mapped[str] = mapped_column(String(128), default="", nullable=False)

    request_headers: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    request_body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    request_body_encoding: Mapped[str] = mapped_column(String(32), default="text", nullable=False)
    response_status: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    response_headers: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    response_body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    response_body_encoding: Mapped[str] = mapped_column(String(32), default="text", nullable=False)

    request_size: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    response_size: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    started_at = mapped_column(DateTime, nullable=True, index=True)
    finished_at = mapped_column(DateTime, nullable=True)
    error_message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_binary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    body_truncated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    redacted_fields: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    session: Mapped[CaptureSession] = relationship(back_populates="flows")
    endpoint: Mapped[ApiEndpoint | None] = relationship(back_populates="flows")


class ApiEndpoint(Base, PKMixin, TimestampMixin, SoftDeleteMixin):
    """接口资产：由流量归一化而来，独立于原始流量。"""
    __tablename__ = "api_endpoints"
    __table_args__ = (
        UniqueConstraint("project_id", "method", "host", "path_template", name="uq_endpoint_fingerprint"),
        Index("ix_endpoint_fingerprint", "fingerprint", unique=True),
    )
    fingerprint: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    method: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    host: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    path_template: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(64), default="未分类", nullable=False, index=True)
    tags: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    owner: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    importance: Mapped[str] = mapped_column(String(16), default="normal", nullable=False, index=True)  # high/normal/low
    version: Mapped[str] = mapped_column(String(32), default="1.0", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    hit_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_seen_at = mapped_column(DateTime, nullable=True)
    ai_category: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    ai_reviewed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)

    project: Mapped[Project | None] = relationship(back_populates="endpoints")
    parameters: Mapped[list[ApiParameter]] = relationship(back_populates="endpoint", cascade="all, delete-orphan")
    schemas: Mapped[list[ApiSchema]] = relationship(back_populates="endpoint", cascade="all, delete-orphan")
    flows: Mapped[list[HttpFlow]] = relationship(back_populates="endpoint")
    test_cases: Mapped[list[TestCase]] = relationship(back_populates="endpoint", cascade="all, delete-orphan")


class ApiParameter(Base, PKMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "api_parameters"
    __table_args__ = (
        UniqueConstraint("endpoint_id", "location", "name", name="uq_param_endpoint_loc_name"),
    )
    endpoint_id: Mapped[int] = mapped_column(ForeignKey("api_endpoints.id", ondelete="CASCADE"), nullable=False, index=True)
    location: Mapped[str] = mapped_column(String(16), nullable=False)  # query/path/header/body/form
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    data_type: Mapped[str] = mapped_column(String(32), default="string", nullable=False)
    required_inferred: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    required_confirmed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)  # None=待人工确认
    sample_value: Mapped[str] = mapped_column(Text, default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_sensitive: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ai_usage: Mapped[str] = mapped_column(Text, default="", nullable=False)
    ai_reviewed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    endpoint: Mapped[ApiEndpoint] = relationship(back_populates="parameters")


class ApiSchema(Base, PKMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "api_schemas"
    endpoint_id: Mapped[int] = mapped_column(ForeignKey("api_endpoints.id", ondelete="CASCADE"), nullable=False, index=True)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)  # request/response
    content_type: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    structure: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    example: Mapped[str] = mapped_column(Text, default="", nullable=False)
    source_flow_id: Mapped[str] = mapped_column(String(64), default="", nullable=False, index=True)

    endpoint: Mapped[ApiEndpoint] = relationship(back_populates="schemas")


class Variable(Base, PKMixin, TimestampMixin, SoftDeleteMixin):
    """全局变量 / Token 变量，供调试与执行使用。值加密存储由服务层负责。"""
    __tablename__ = "variables"
    __table_args__ = (
        UniqueConstraint("scope", "ref_id", "name", name="uq_var_scope_ref_name"),
    )
    scope: Mapped[str] = mapped_column(String(16), default="global", nullable=False, index=True)
    ref_id: Mapped[int] = mapped_column(Integer, default=0, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    value: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_secret: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)


class BusinessScenario(Base, PKMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "business_scenarios"
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="draft", nullable=False)
    ai_generated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ai_reviewed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    project: Mapped[Project | None] = relationship(back_populates="scenarios")
    steps: Mapped[list[ScenarioStep]] = relationship(back_populates="scenario", cascade="all, delete-orphan", order_by="ScenarioStep.order_no")


class ScenarioStep(Base, PKMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "scenario_steps"
    scenario_id: Mapped[int] = mapped_column(ForeignKey("business_scenarios.id", ondelete="CASCADE"), nullable=False, index=True)
    endpoint_id: Mapped[int | None] = mapped_column(ForeignKey("api_endpoints.id", ondelete="SET NULL"), nullable=True)
    order_no: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    name: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    request_config: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    extract_config: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    assert_config: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    scenario: Mapped[BusinessScenario] = relationship(back_populates="steps")


class TestSuite(Base, PKMixin, TimestampMixin, SoftDeleteMixin):
    """测试计划 / 套件。"""
    __tablename__ = "test_suites"
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    environment_id: Mapped[int | None] = mapped_column(ForeignKey("environments.id", ondelete="SET NULL"), nullable=True)
    case_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    scenario_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class TestCase(Base, PKMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "test_cases"
    __table_args__ = (UniqueConstraint("project_id", "case_no", name="uq_case_project_no"),)
    case_no: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True)
    endpoint_id: Mapped[int | None] = mapped_column(ForeignKey("api_endpoints.id", ondelete="SET NULL"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    precondition: Mapped[str] = mapped_column(Text, default="", nullable=False)
    method: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    path: Mapped[str] = mapped_column(Text, default="", nullable=False)
    request_config: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    expected_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    expected_response: Mapped[str] = mapped_column(Text, default="", nullable=False)
    assertions: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    priority: Mapped[str] = mapped_column(String(16), default="P2", nullable=False, index=True)
    case_type: Mapped[str] = mapped_column(String(32), default="normal", nullable=False, index=True)
    expected_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # 无业务依据 = 待确认
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    source: Mapped[str] = mapped_column(String(32), default="manual", nullable=False)  # manual/generated/ai
    ai_reviewed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)

    endpoint: Mapped[ApiEndpoint | None] = relationship(back_populates="test_cases")


class TestExecution(Base, PKMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "test_executions"
    execution_no: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True)
    environment_id: Mapped[int | None] = mapped_column(ForeignKey("environments.id", ondelete="SET NULL"), nullable=True)
    suite_id: Mapped[int | None] = mapped_column(ForeignKey("test_suites.id", ondelete="SET NULL"), nullable=True)
    trigger: Mapped[str] = mapped_column(String(32), default="manual", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False, index=True)  # pending/running/passed/failed/error
    total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    passed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    skipped: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    errored: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pass_rate: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    avg_duration_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    p95_duration_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    started_at = mapped_column(DateTime, nullable=True, index=True)
    finished_at = mapped_column(DateTime, nullable=True)
    error_message: Mapped[str] = mapped_column(Text, default="", nullable=False)

    results: Mapped[list[ExecutionResult]] = relationship(back_populates="execution", cascade="all, delete-orphan")


class ExecutionResult(Base, PKMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "execution_results"
    __table_args__ = (Index("ix_result_execution_case", "execution_id", "case_id"),)
    execution_id: Mapped[int] = mapped_column(ForeignKey("test_executions.id", ondelete="CASCADE"), nullable=False, index=True)
    case_id: Mapped[int | None] = mapped_column(ForeignKey("test_cases.id", ondelete="SET NULL"), nullable=True)
    case_no: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    case_name: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    endpoint_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, index=True)  # passed/failed/skipped/error
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    request_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    response_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    assertion_details: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    error_message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    extracted_vars: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)

    execution: Mapped[TestExecution] = relationship(back_populates="results")


class ExecutionLog(Base, PKMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "execution_logs"
    execution_id: Mapped[int] = mapped_column(ForeignKey("test_executions.id", ondelete="CASCADE"), nullable=False, index=True)
    case_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    level: Mapped[str] = mapped_column(String(16), default="INFO", nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    context: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class AuditLog(Base, PKMixin, TimestampMixin):
    """审计日志：谁在什么时候对什么资源做了什么。不软删。"""
    __tablename__ = "audit_logs"
    actor: Mapped[str] = mapped_column(String(64), default="system", nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    resource_type: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    resource_id: Mapped[str] = mapped_column(String(64), default="", nullable=False, index=True)
    detail: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    ip: Mapped[str] = mapped_column(String(64), default="", nullable=False)


class SystemLog(Base, PKMixin, TimestampMixin):
    """运行日志：默认落库，替代 logs/ 目录下的平台日志文件。只追加、不软删，按保留期清理。"""
    __tablename__ = "system_logs"
    __table_args__ = (
        Index("ix_system_log_level_time", "level", "created_at"),
        Index("ix_system_log_logger", "logger"),
    )
    level: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    logger: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    context: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class SystemSetting(Base, TimestampMixin):
    """系统级可写配置（界面文案、演示账号等），避免把产品信息写死在前端。"""
    __tablename__ = "system_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class FlowAttachment(Base, PKMixin, TimestampMixin):
    """二进制流量附件（可选存储）。"""
    __tablename__ = "flow_attachments"
    flow_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)  # request/response
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(128), default="application/octet-stream", nullable=False)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    size: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
