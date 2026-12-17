"""流量解析：内容类型识别、结构提取、参数推断、路径归一化、接口指纹。"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from typing import Any
from urllib.parse import parse_qsl, urlsplit

try:
    from xml.etree import ElementTree as ET
except ImportError:  # pragma: no cover
    ET = None  # type: ignore[assignment]

UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
HEX_RE = re.compile(r"^[0-9a-fA-F]{16,64}$")
NUM_RE = re.compile(r"^\d+$")


def content_type_of(headers: dict[str, str]) -> str:
    for k, v in (headers or {}).items():
        if k.lower() == "content-type":
            return str(v).split(";")[0].strip().lower()
    return ""


def is_graphql(body: str, content_type: str) -> bool:
    if "graphql" in content_type:
        return True
    try:
        data = json.loads(body)
        return isinstance(data, dict) and ("query" in data or "mutation" in data)
    except (ValueError, TypeError):
        return False


def decode_body(content: bytes, max_size: int) -> tuple[str, bool, bool, str]:
    """返回 (文本, 是否二进制, 是否截断, 编码标识)。"""
    truncated = len(content) > max_size
    raw = content[:max_size]
    if not raw:
        return "", False, truncated, "text"
    if b"\x00" in raw:
        return raw.hex(), True, truncated, "binary_hex"
    try:
        return raw.decode("utf-8"), False, truncated, "utf-8"
    except UnicodeDecodeError:
        # 尝试常见中文编码，避免把 GBK 响应误判成二进制
        for enc in ("gb18030", "latin-1"):
            try:
                return raw.decode(enc), False, truncated, enc
            except UnicodeDecodeError:
                continue
        return raw.hex(), True, truncated, "binary_hex"


def parse_body(body: str, content_type: str) -> Any:
    """按 Content-Type 解析 body，失败时原样返回字符串。"""
    if not body:
        return None
    try:
        if "json" in content_type:
            return json.loads(body)
        if "x-www-form-urlencoded" in content_type:
            return dict(parse_qsl(body, keep_blank_values=True))
        if "xml" in content_type and ET is not None:
            root = ET.fromstring(body)
            return xml_to_dict(root)
    except (ValueError, TypeError, ET.ParseError if ET else ValueError):
        return body
    return body


def xml_to_dict(element: Any) -> dict[str, Any]:
    children = list(element)
    if not children:
        return {element.tag: element.text or ""}
    return {element.tag: {child.tag: (child.text or "") for child in children}}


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
    """提取 JSON 层级结构（抑制过深嵌套）。"""
    if depth >= max_depth:
        return {"type": "truncated"}
    if isinstance(obj, dict):
        return {
            "type": "object",
            "properties": {
                str(k): extract_structure(v, depth + 1, max_depth) for k, v in obj.items()
            },
        }
    if isinstance(obj, list):
        return {
            "type": "array",
            "items": extract_structure(obj[0], depth + 1, max_depth) if obj else {"type": "unknown"},
        }
    return {"type": infer_type(obj)}


def flatten_params(
    obj: Any, location: str, prefix: str = "", depth: int = 0
) -> list[dict[str, Any]]:
    """展平参数，包含嵌套字段（点号路径）。"""
    if depth > 5 or not isinstance(obj, dict):
        return []
    params: list[dict[str, Any]] = []
    for key, value in obj.items():
        name = f"{prefix}.{key}" if prefix else str(key)
        params.append(
            {
                "name": name,
                "location": location,
                "data_type": infer_type(value),
                "sample_value": str(value)[:200] if not isinstance(value, (dict, list)) else "",
                # 抓包样本只能证明"出现过"，不能证明业务必填 → 推断值，待人工确认
                "required_inferred": False,
            }
        )
        if isinstance(value, dict):
            params.extend(flatten_params(value, location, name, depth + 1))
    return params


def normalize_path(path: str) -> tuple[str, list[dict[str, str]]]:
    """保守的动态路径识别：仅识别数字、UUID、长十六进制段。"""
    parts = [p for p in path.split("/") if p != ""]
    candidates: list[dict[str, str]] = []
    normalized: list[str] = []
    for idx, part in enumerate(parts):
        kind = ""
        if NUM_RE.match(part):
            kind = "id"
        elif UUID_RE.match(part):
            kind = "uuid"
        elif HEX_RE.match(part):
            kind = "hex"
        if kind:
            candidates.append({"segment": part, "kind": kind, "index": str(idx)})
            normalized.append(f"{{{kind}}}")
        else:
            normalized.append(part)
    return "/" + "/".join(normalized), candidates


def fingerprint(project_id: int | None, method: str, host: str, path_template: str) -> str:
    """接口指纹 = 项目 + Method + Host + 规范化 Path；Query 不参与。"""
    raw = f"{project_id or 0}|{method.upper()}|{host.lower()}|{path_template}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]


def parse_request(
    method: str, url: str, headers: dict[str, str], body: str, max_size: int
) -> dict[str, Any]:
    split = urlsplit(url)
    query = dict(parse_qsl(split.query, keep_blank_values=True))
    ct = content_type_of(headers)
    parsed_body = parse_body(body, ct)
    params: list[dict[str, Any]] = [
        {
            "name": k,
            "location": "query",
            "data_type": infer_type(v),
            "sample_value": str(v)[:200],
            "required_inferred": False,
        }
        for k, v in query.items()
    ]
    if isinstance(parsed_body, dict):
        params.extend(flatten_params(parsed_body, "body"))
    path_template, dynamic = normalize_path(split.path)
    return {
        "method": method.upper(),
        "url": url,
        "host": split.netloc,
        "path": split.path,
        "path_template": path_template,
        "dynamic_segments": dynamic,
        "query": query,
        "query_string": split.query,
        "content_type": ct,
        "is_graphql": is_graphql(body, ct),
        "parsed_body": parsed_body,
        "params": params,
        "structure": extract_structure(parsed_body) if parsed_body is not None else {},
        "body": body,
    }


def parse_response(headers: dict[str, str], body: str) -> dict[str, Any]:
    ct = content_type_of(headers)
    parsed = parse_body(body, ct)
    return {
        "content_type": ct,
        "parsed_body": parsed,
        "structure": extract_structure(parsed) if parsed is not None else {},
    }


def new_flow_id() -> str:
    return uuid.uuid4().hex
