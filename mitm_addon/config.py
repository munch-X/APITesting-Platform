"""采集插件配置：全部通过环境变量注入，与平台后端解耦。"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

DEFAULT_SENSITIVE_KEYS = [
    "password", "passwd", "pwd", "token", "access_token", "refresh_token",
    "authorization", "cookie", "set-cookie", "secret", "api_key", "apikey",
    "id_card", "idcard", "ssn", "phone", "mobile", "id_number",
]
# 静态资源扩展名：默认过滤，避免图片/字体/脚本淹没接口流量
DEFAULT_STATIC_EXTENSIONS = [
    ".js", ".css", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".woff",
    ".woff2", ".ttf", ".eot", ".map", ".mp4", ".webp", ".avif",
]


def _env_list(name: str, default: list[str] | None = None) -> list[str]:
    raw = os.getenv(name, "")
    if not raw:
        return list(default or [])
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(x) for x in parsed]
    except (ValueError, TypeError):
        pass
    return [x.strip() for x in raw.split(",") if x.strip()]


@dataclass
class CaptureConfig:
    # 上报目标
    api_base: str = field(default_factory=lambda: os.getenv("CAPTURE_API_BASE", "http://127.0.0.1:8000/api/v1"))
    api_token: str = field(default_factory=lambda: os.getenv("CAPTURE_API_TOKEN", "change-me-capture-token"))
    capture_id: str = field(default_factory=lambda: os.getenv("CAPTURE_ID", "default"))
    project_id: int | None = field(default_factory=lambda: _env_int("CAPTURE_PROJECT_ID"))
    application_id: int | None = field(default_factory=lambda: _env_int("CAPTURE_APPLICATION_ID"))

    # 本地可靠缓冲
    buffer_db: str = field(default_factory=lambda: os.getenv("CAPTURE_BUFFER_DB", "./data/capture_buffer.db"))
    upload_interval: float = field(default_factory=lambda: float(os.getenv("CAPTURE_UPLOAD_INTERVAL", "2")))
    batch_size: int = field(default_factory=lambda: int(os.getenv("CAPTURE_BATCH_SIZE", "50")))
    max_retries: int = field(default_factory=lambda: int(os.getenv("CAPTURE_MAX_RETRIES", "8")))

    # 流量限制与过滤
    max_body_size: int = field(default_factory=lambda: int(os.getenv("MAX_BODY_SIZE", str(2 * 1024 * 1024))))
    domain_whitelist: list[str] = field(default_factory=lambda: _env_list("CAPTURE_DOMAIN_WHITELIST"))
    domain_blacklist: list[str] = field(default_factory=lambda: _env_list("CAPTURE_DOMAIN_BLACKLIST"))
    method_filter: list[str] = field(default_factory=lambda: _env_list("CAPTURE_METHOD_FILTER"))
    static_extensions: list[str] = field(default_factory=lambda: _env_list("CAPTURE_STATIC_EXTENSIONS", DEFAULT_STATIC_EXTENSIONS))
    filter_static: bool = field(default_factory=lambda: os.getenv("CAPTURE_FILTER_STATIC", "true").lower() == "true")
    capture_websocket: bool = field(default_factory=lambda: os.getenv("CAPTURE_WEBSOCKET", "true").lower() == "true")

    # 脱敏
    sensitive_keys: list[str] = field(default_factory=lambda: _env_list("CAPTURE_SENSITIVE_KEYS", DEFAULT_SENSITIVE_KEYS))

    def should_capture(self, host: str, path: str, method: str) -> bool:
        host_l = host.lower()
        if self.domain_blacklist and any(_match_domain(host_l, d) for d in self.domain_blacklist):
            return False
        if self.domain_whitelist and not any(_match_domain(host_l, d) for d in self.domain_whitelist):
            return False
        if self.method_filter and method.upper() not in {m.upper() for m in self.method_filter}:
            return False
        if self.filter_static and path.lower().split("?")[0].endswith(tuple(self.static_extensions)):
            return False
        return True


def _env_int(name: str) -> int | None:
    raw = os.getenv(name, "")
    try:
        return int(raw) if raw else None
    except ValueError:
        return None


def _match_domain(host: str, pattern: str) -> bool:
    pattern = pattern.strip().lower().lstrip(".")
    if not pattern:
        return False
    if pattern.startswith("*"):
        return host.endswith(pattern[1:])
    return host == pattern or host.endswith("." + pattern)
