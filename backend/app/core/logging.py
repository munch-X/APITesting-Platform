"""统一日志配置。禁止在日志中输出明文密码 / Cookie / Token。"""
from __future__ import annotations

import logging
import os
import re
import sys
from typing import Any

SENSITIVE_KEY = re.compile(
    r"(pass(word|wd)?|token|secret|authorization|cookie|set-cookie|idcard|id_card|身份证)",
    re.IGNORECASE,
)


def redact(value: Any) -> Any:
    """递归脱敏：命中敏感键的值替换为 ***。"""
    if isinstance(value, dict):
        return {
            k: ("***" if SENSITIVE_KEY.search(str(k)) else redact(v))
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    return value


def configure_logging(level: str = "INFO") -> None:
    # 相对进程工作目录，Docker 中 WORKDIR=/app，映射到宿主机 ./logs
    log_dir = os.path.abspath(os.getenv("LOG_DIR", "./logs"))
    os.makedirs(log_dir, exist_ok=True)
    fmt = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    handlers: list[logging.Handler] = [
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(os.path.join(log_dir, "platform.log"), encoding="utf-8"),
    ]
    for h in handlers:
        h.setFormatter(logging.Formatter(fmt))
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    for h in handlers:
        root.addHandler(h)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
