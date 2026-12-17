"""后端侧请求/响应结构解析（不依赖 mitmproxy 运行时）。"""
from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import parse_qsl, urlsplit

UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
NUM_RE = re.compile(r"^\d+$")
HEX_RE = re.compile(r"^[0-9a-fA-F]{16,64}$")


def content_type_of(headers: dict[str, str]) -> str:
    for k, v in (headers or {}).items():
        if str(k).lower() == "content-type":
            return str(v).split(";")[0].strip().lower()
    return ""


def parse_body(body: str, content_type: str) -> Any:
    if not body:
        return None
    try:
        if "json" in content_type:
            return json.loads(body)
        if "x-www-form-urlencoded" in content_type:
            return dict(parse_qsl(body, keep_blank_values=True))
    except (ValueError, TypeError):
        return body
    return body


def infer_type(value: Any) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, list):
        return "array"
    return "string"


def extract_structure(obj: Any, depth: int = 0, max_depth: int = 6) -> dict[str, Any]:
    if depth >= max_depth:
        return {"type": "truncated"}
    if isinstance(obj, dict):
        return {
            "type": "object",
            "properties": {str(k): extract_structure(v, depth + 1, max_depth) for k, v in obj.items()},
        }
    if isinstance(obj, list):
        return {
            "type": "array",
            "items": extract_structure(obj[0], depth + 1, max_depth) if obj else {"type": "unknown"},
        }
    return {"type": infer_type(obj)}


def flatten_params(obj: Any, location: str, prefix: str = "") -> list[dict[str, Any]]:
    if not isinstance(obj, dict):
        return []
    result: list[dict[str, Any]] = []
    for key, value in obj.items():
        name = f"{prefix}.{key}" if prefix else str(key)
        result.append(
            {
                "name": name,
                "location": location,
                "data_type": infer_type(value),
                "sample_value": str(value)[:200] if not isinstance(value, (dict, list)) else "",
            }
        )
        if isinstance(value, dict):
            result.extend(flatten_params(value, location, name))
    return result


def normalize_path(path: str) -> tuple[str, list[dict[str, str]]]:
    parts = [p for p in path.split("/") if p]
    template: list[str] = []
    candidates: list[dict[str, str]] = []
    for idx, part in enumerate(parts):
        kind = "id" if NUM_RE.match(part) else "uuid" if UUID_RE.match(part) else "hex" if HEX_RE.match(part) else ""
        if kind:
            candidates.append({"segment": part, "kind": kind, "index": str(idx)})
            template.append(f"{{{kind}}}")
        else:
            template.append(part)
    return "/" + "/".join(template), candidates


def query_params_of(url: str) -> dict[str, str]:
    return dict(parse_qsl(urlsplit(url).query, keep_blank_values=True))
