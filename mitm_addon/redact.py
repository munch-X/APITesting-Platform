"""敏感字段脱敏：递归处理 dict/list，返回脱敏后数据与命中的路径列表。

绝不把明文密码 / Cookie / Token 写入日志或落库。
"""
from __future__ import annotations

import re
from typing import Any

from config import DEFAULT_SENSITIVE_KEYS

REDACTED = "***REDACTED***"
_KEY_RE = re.compile(
    r"(pass(word|wd)?|token|secret|authorization|cookie|set[-_]?cookie|api[-_]?key|"
    r"id[-_]?card|ssn|phone|mobile|id[-_]?number)",
    re.IGNORECASE,
)
_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=-]+", re.IGNORECASE)


def redact_json(
    obj: Any, extra_keys: list[str] | None = None, path: str = "$"
) -> tuple[Any, list[str]]:
    """递归脱敏 JSON 结构。"""
    hits: list[str] = []
    keys = set(DEFAULT_SENSITIVE_KEYS) | set(extra_keys or [])
    result = _walk(obj, keys, path, hits)
    return result, hits


def _walk(obj: Any, keys: set[str], path: str, hits: list[str]) -> Any:
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for key, value in obj.items():
            cur = f"{path}.{key}"
            key_l = str(key).lower().replace("-", "_")
            if _KEY_RE.search(key_l) or key_l in keys:
                hits.append(cur)
                out[key] = REDACTED
            else:
                out[key] = _walk(value, keys, cur, hits)
        return out
    if isinstance(obj, list):
        return [_walk(item, keys, f"{path}[{i}]", hits) for i, item in enumerate(obj)]
    if isinstance(obj, str):
        return _BEARER_RE.sub(r"\1" + REDACTED, obj)
    return obj


def redact_headers(headers: Any, extra_keys: list[str] | None = None) -> tuple[dict[str, str], list[str]]:
    """Header 单独处理：Authorization/Cookie/Set-Cookie/X-*-Token 等。"""
    out: dict[str, str] = {}
    hits: list[str] = []
    keys = set(DEFAULT_SENSITIVE_KEYS) | set(extra_keys or [])
    for k, v in dict(headers or {}).items():
        key_l = str(k).lower().replace("-", "_")
        if _KEY_RE.search(key_l) or key_l in keys:
            out[k] = REDACTED
            hits.append(f"$.headers.{k}")
        else:
            out[k] = str(v)
    return out, hits


def redact_text(text: str, extra_keys: list[str] | None = None) -> str:
    """文本兜底脱敏：匹配 key=value / "key": "value" / Bearer xxx。"""
    redacted = _BEARER_RE.sub(r"\1" + REDACTED, text)
    keys = list(set(DEFAULT_SENSITIVE_KEYS) | set(extra_keys or []))
    pattern = r'(?i)("?' + "|".join(re.escape(k) for k in keys) + r'"?\s*[:=]\s*["\']?)([^"\'&,\s}]+)'
    return re.sub(pattern, r"\1" + REDACTED, redacted)
