"""统一日志配置。禁止在日志中输出明文密码 / Cookie / Token。

默认写入数据库 system_logs（系统管理 → 运行日志可查）；文件日志需 LOG_TO_FILE=true 显式开启，
因此不再默认创建 logs/ 目录。控制台始终保留，便于容器/进程启动时排障。
"""
from __future__ import annotations

import logging
import os
import queue
import re
import sys
import threading
from typing import Any

SENSITIVE_KEY = re.compile(
    r"(pass(word|wd)?|token|secret|authorization|cookie|set-cookie|idcard|id_card|身份证)",
    re.IGNORECASE,
)
# 形如 password=xxx / token: xxx 的赋值片段，写库前统一打码
_SENSITIVE_ASSIGN = re.compile(
    r"\b(pass(word|wd)?|token|secret|authorization|cookie|set-cookie|idcard|id_card|身份证)\s*[=:]\s*([^\s,;]+)",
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


def scrub(text: str) -> str:
    """对格式化后的日志文本做赋值型敏感信息打码。"""
    return _SENSITIVE_ASSIGN.sub(lambda m: f"{m.group(1)}=***", text)


class DatabaseLogHandler(logging.Handler):
    """队列 + 后台线程批量写库；任何写库失败都静默，绝不影响业务请求。"""

    def __init__(self, max_queue: int = 5000, batch_size: int = 50) -> None:
        super().__init__()
        self._queue: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=max(1, max_queue))
        self._batch_size = max(1, batch_size)
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._run, name="db-log-writer", daemon=True
        )
        self._thread.start()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = scrub(record.getMessage())
            if isinstance(record.msg, dict):
                message = str(redact(record.msg))
            self._queue.put_nowait(
                {
                    "level": record.levelname[:16],
                    "logger": record.name[:128],
                    "message": message[:20000],
                    "context": {
                        "module": record.module,
                        "func": record.funcName,
                        "line": record.lineno,
                    },
                }
            )
        except Exception:
            self.handleError(record)

    def _run(self) -> None:
        batch: list[dict[str, Any]] = []
        while True:
            try:
                batch.append(self._queue.get(timeout=0.5))
            except queue.Empty:
                pass
            if batch and (len(batch) >= self._batch_size or self._queue.empty()):
                self._flush(batch)
                batch = []
            if self._stop.is_set() and self._queue.empty():
                break
        if batch:
            self._flush(batch)

    @staticmethod
    def _flush(batch: list[dict[str, Any]]) -> None:
        try:
            from app.db.base import SessionLocal
            from app.db.models import SystemLog

            db = SessionLocal()
            try:
                db.add_all([SystemLog(**item) for item in batch])
                db.commit()
            finally:
                db.close()
        except Exception:
            # 日志设施永不反向影响业务：表未迁移/数据库短暂不可用时丢弃本批次。
            pass

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)
        super().close()


def configure_logging(level: str = "INFO") -> None:
    from app.config import settings

    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
        try:
            handler.close()
        except Exception:
            pass

    fmt = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    formatter = logging.Formatter(fmt)

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(formatter)
    root.addHandler(console)

    if settings.LOG_TO_DB:
        try:
            db_handler = DatabaseLogHandler(
                max_queue=settings.LOG_DB_QUEUE_SIZE,
                batch_size=settings.LOG_DB_BATCH_SIZE,
            )
            db_handler.setFormatter(formatter)
            root.addHandler(db_handler)
        except Exception as exc:  # pragma: no cover - 线程创建失败属于极端情况
            print(f"[WARN] 数据库日志处理器启动失败：{exc}", file=sys.stderr)

    if settings.LOG_TO_FILE:
        log_dir = os.path.abspath(settings.LOG_DIR)
        os.makedirs(log_dir, exist_ok=True)
        file_handler = logging.FileHandler(
            os.path.join(log_dir, "platform.log"), encoding="utf-8"
        )
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)

    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    # 框架层逐请求/逐连接的 INFO 会淹没业务日志，统一降到 WARNING
    for noisy in ("uvicorn.access", "httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def shutdown_logging() -> None:
    """应用退出前排空数据库日志队列，避免尾部日志丢失。"""
    root = logging.getLogger()
    for handler in list(root.handlers):
        if isinstance(handler, DatabaseLogHandler):
            root.removeHandler(handler)
            try:
                handler.close()
            except Exception:
                pass


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
