"""统一配置：全部来自环境变量 / .env，禁止在代码中硬编码凭据。"""
from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Any

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"), env_file_encoding="utf-8", extra="ignore"
    )

    # 产品名只作默认值，运行期可在「系统管理 → 界面配置」修改，页面不写死
    APP_NAME: str = "APITesting-Platform"
    ENV: str = "local"
    DEBUG: bool = True
    SECRET_KEY: str = "dev-only-secret-change-me"
    LOG_LEVEL: str = "INFO"
    # 运行日志默认写数据库，在「系统管理 → 运行日志」查看，不再默认生成 logs/ 目录；
    # 需要落盘排障时显式开启 LOG_TO_FILE=true，文件写到 LOG_DIR/platform.log。
    LOG_TO_DB: bool = True
    LOG_TO_FILE: bool = False
    LOG_DIR: str = "./logs"
    LOG_DB_QUEUE_SIZE: int = 5000
    LOG_DB_BATCH_SIZE: int = 50
    LOG_RETENTION_DAYS: int = 7

    DATABASE_URL: str = "sqlite:///./data/platform.db"
    # PostgreSQL 连接池（QueuePool）参数，仅对服务端数据库生效
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20
    DB_POOL_RECYCLE: int = 1800
    DB_POOL_TIMEOUT: int = 30
    DB_CONNECT_TIMEOUT: int = 10

    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440
    DEFAULT_ADMIN_USERNAME: str = "admin"
    DEFAULT_ADMIN_PASSWORD: str = "admin123456"

    MAX_BODY_SIZE: int = 2 * 1024 * 1024
    # NoDecode：让字段校验器接收原始字符串，支持逗号分隔与 JSON 两种写法
    # "*" 表示放开任意来源（本地/局域网测试）；生产环境在 .env 中列出具体域名收紧
    CORS_ORIGINS: Annotated[list[str], NoDecode] = ["*"]
    # 通配来源时不允许携带凭据，避免「任意站点 + allow_credentials」的跨域数据泄露组合；
    # 本平台令牌存 localStorage，不依赖 Cookie，因此默认关闭不影响任何功能。
    CORS_ALLOW_CREDENTIALS: bool = False
    ALLOWED_TARGET_HOSTS: Annotated[list[str], NoDecode] = []
    ALLOW_PRIVATE_NETWORK: bool = False

    UPLOAD_DIR: str = "./data/uploads"
    CAPTURE_BUFFER_DB: str = "./data/capture_buffer.db"
    # 前端构建产物目录（tar.gz 单端口部署时由后端托管）；留空则自动探测 <项目根>/frontend/dist
    FRONTEND_DIST: str = ""

    # 留空时由 /capture/sessions/{id}/start 的请求地址自动推导（适配任意后端端口/局域网地址）；
    # Docker Compose 中显式配置为 http://backend:8000/api/v1
    CAPTURE_API_BASE: str = ""
    CAPTURE_API_TOKEN: str = "change-me-capture-token"

    # 一键链路测试的目标站点与凭据：默认均为示例值，换产品只需改环境变量/.env，不改代码。
    # 真实站点请写在本地 .env（已 gitignore、不随包分发），不要提交或打包。
    BZ_BASE_URL: str = "https://api.example.com"
    BZ_USER: str = ""
    BZ_PASSWORD: str = ""
    PIPELINE_TARGET_NAME: str = "示例站点"
    PIPELINE_LOGIN_PATH: str = "/api/v1/login"
    PIPELINE_BIZ_PATH: str = "/api/v1/account"
    # 业务必带头，格式 "k=v,k=v"；空表示不注入
    PIPELINE_BIZ_HEADERS: str = "clienttype=1,source=2"
    PIPELINE_TOKEN_PATH: str = "$.data.token"
    # 以下为链路自动维护的资产标识，默认均为示例值；换产品时可在 .env 覆盖
    PIPELINE_CAPTURE_ID: str = "chain-example-login"
    PIPELINE_PROJECT_CODE: str = "EXAMPLE_CHAIN"
    PIPELINE_PROJECT_NAME: str = "链路测试项目"
    PIPELINE_ENV_NAME: str = "示例环境"
    PIPELINE_SESSION_NAME: str = "登录链路·主动采集"
    PIPELINE_SCENARIO_NAME: str = "示例站点·登录到业务接口链路"
    PIPELINE_SUITE_NAME: str = "示例站点·登录链路回归"

    AI_ENABLED: bool = False
    AI_PROVIDER: str = "openai_compatible"
    AI_BASE_URL: str = ""
    AI_API_KEY: str = ""
    AI_MODEL: str = "gpt-4o-mini"

    @field_validator("CORS_ORIGINS", "ALLOWED_TARGET_HOSTS", mode="before")
    @classmethod
    def _split_list(cls, v: Any) -> Any:
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("["):
                import json

                return json.loads(v)
            return [item.strip() for item in v.split(",") if item.strip()]
        return v

    @property
    def is_sqlite(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite")

    @property
    def is_postgres(self) -> bool:
        return self.DATABASE_URL.startswith("postgresql")

    def validate_runtime_security(self) -> None:
        """非本地环境启动前强制校验弱默认凭据，避免带默认密钥直接上生产。"""
        if self.ENV.lower() in ("local", "dev", "development", "test", "testing"):
            return
        weak = []
        if self.SECRET_KEY in ("dev-only-secret-change-me", "please-change-this-secret-key-in-production", "", "change-me"):
            weak.append("SECRET_KEY")
        if self.DEFAULT_ADMIN_PASSWORD in ("admin123456", "", "change-me", "admin"):
            weak.append("DEFAULT_ADMIN_PASSWORD")
        if self.CAPTURE_API_TOKEN in ("change-me-capture-token", ""):
            weak.append("CAPTURE_API_TOKEN")
        if self.CORS_ALLOW_CREDENTIALS and "*" in self.CORS_ORIGINS:
            weak.append("CORS_ORIGINS/CORS_ALLOW_CREDENTIALS(通配来源不得携带凭据)")
        if weak:
            raise RuntimeError(
                f"ENV={self.ENV} 使用了不安全的默认安全配置：{', '.join(weak)}；"
                "请在 .env / 环境变量中设置强随机值后再启动"
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
