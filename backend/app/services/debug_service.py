"""接口调试执行服务：变量替换、请求构造、SSRF 校验、安全响应截断。"""
from __future__ import annotations

import json
import re
import time
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.core.errors import ForbiddenError, ValidationAppError
from app.core.ssrf import resolve_and_validate
from app.db.models import Environment, Variable

VAR_RE = re.compile(r"\{\{\s*([A-Za-z0-9_.\-]+)\s*\}\}")


def load_variables(db: Session, environment_id: int | None) -> dict[str, str]:
    variables: dict[str, str] = {}
    globals_ = (
        db.query(Variable)
        .filter(Variable.scope == "global", Variable.is_deleted.is_(False))
        .all()
    )
    for v in globals_:
        variables[v.name] = v.value
    if environment_id:
        env = db.get(Environment, environment_id)
        if env is None or env.is_deleted:
            raise ValidationAppError("环境不存在")
        variables.update({str(k): str(v) for k, v in (env.variables or {}).items()})
    return variables


def substitute(value: Any, variables: dict[str, str]) -> Any:
    if isinstance(value, str):
        def repl(match: re.Match[str]) -> str:
            return variables.get(match.group(1), match.group(0))
        return VAR_RE.sub(repl, value)
    if isinstance(value, dict):
        return {k: substitute(v, variables) for k, v in value.items()}
    if isinstance(value, list):
        return [substitute(v, variables) for v in value]
    return value


def _safe_headers(headers: dict[str, Any]) -> dict[str, str]:
    return {str(k): str(v) for k, v in (headers or {}).items()}


def send(
    db: Session,
    *,
    method: str,
    url: str,
    headers: dict[str, Any] | None = None,
    query: dict[str, Any] | None = None,
    body_type: str = "none",
    body: Any = None,
    timeout: float = 10.0,
    verify_ssl: bool = True,
    environment_id: int | None = None,
    extra_variables: dict[str, str] | None = None,
) -> dict[str, Any]:
    method = method.upper()
    allowed = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
    if method not in allowed:
        raise ValidationAppError(f"不支持的请求方法 {method}")

    variables = load_variables(db, environment_id)
    variables.update(extra_variables or {})
    final_url = str(substitute(url, variables))
    final_query = substitute(query or {}, variables)
    final_headers = _safe_headers(substitute(headers or {}, variables))
    final_body = substitute(body, variables)

    safe_url, host = resolve_and_validate(final_url)

    kwargs: dict[str, Any] = {
        "method": method,
        "url": safe_url,
        "headers": final_headers,
        "params": final_query,
        "timeout": max(0.1, min(float(timeout), 120.0)),
    }
    if body_type == "json":
        kwargs["json"] = final_body if isinstance(final_body, (dict, list)) else _try_json(final_body)
    elif body_type == "form":
        kwargs["data"] = final_body if isinstance(final_body, dict) else {}
    elif body_type == "multipart":
        kwargs["files"] = final_body if isinstance(final_body, dict) else {}
    elif body_type == "raw":
        kwargs["content"] = str(final_body or "").encode("utf-8")
    elif body_type != "none":
        raise ValidationAppError("body_type 必须是 none/json/form/multipart/raw")

    started = time.perf_counter()
    try:
        # verify / follow_redirects 必须在 Client 上设置（httpx 0.28+ 的 request() 不再接受）
        with httpx.Client(verify=bool(verify_ssl), follow_redirects=False) as client:
            response = client.request(**kwargs)
        duration = int((time.perf_counter() - started) * 1000)
        return {
            "status_code": response.status_code,
            "headers": dict(response.headers),
            "body": response.text[: settings.MAX_BODY_SIZE],
            "body_truncated": len(response.content) > settings.MAX_BODY_SIZE,
            "duration_ms": duration,
            "host": host,
            "error": "",
            "request": {
                "method": method,
                "url": str(response.request.url),
                "headers": final_headers,
                "body_type": body_type,
            },
        }
    except httpx.HTTPError as exc:
        duration = int((time.perf_counter() - started) * 1000)
        return {
            "status_code": None, "headers": {}, "body": "", "body_truncated": False,
            "duration_ms": duration, "host": host, "error": str(exc)[:1000],
            "request": {"method": method, "url": safe_url, "headers": final_headers, "body_type": body_type},
        }


def _try_json(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(str(value))
    except (ValueError, TypeError) as exc:
        raise ValidationAppError("JSON body 格式非法") from exc
