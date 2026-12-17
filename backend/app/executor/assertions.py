"""断言引擎：只支持声明式断言，绝不执行用户提供的 Python 代码。"""
from __future__ import annotations

import re
from typing import Any

from jsonpath_ng import parse as jsonpath_parse

SUPPORTED = {
    "status_code", "json_field", "jsonpath", "contains", "not_contains",
    "regex", "response_time", "header", "schema",
}
FORBIDDEN = {"python", "script", "eval", "exec", "code", "custom_python"}


def _compare(actual: Any, expected: Any, op: str) -> bool:
    op = (op or "eq").lower()
    try:
        if op == "eq":
            return actual == expected
        if op == "ne":
            return actual != expected
        if op == "contains":
            return str(expected) in str(actual)
        if op == "not_contains":
            return str(expected) not in str(actual)
        if op == "in":
            return actual in expected
        if op == "exists":
            return actual is not None
        if op == "regex":
            return re.search(str(expected), str(actual)) is not None
        if op == "gt":
            return float(actual) > float(expected)
        if op == "gte":
            return float(actual) >= float(expected)
        if op == "lt":
            return float(actual) < float(expected)
        if op == "lte":
            return float(actual) <= float(expected)
        if op == "length":
            return len(actual) == int(expected)
    except (TypeError, ValueError):
        return False
    return False


def _schema_matches(actual: Any, expected: dict[str, Any]) -> tuple[bool, str]:
    """轻量 Schema 校验：type / properties / items，避免引入复杂依赖。"""
    expect_type = expected.get("type")
    type_map = {
        "object": dict, "array": list, "string": str, "integer": int,
        "number": (int, float), "boolean": bool, "null": type(None),
    }
    if expect_type:
        py_type = type_map.get(str(expect_type))
        if py_type is None:
            return False, f"未知类型 {expect_type}"
        if expect_type == "integer" and isinstance(actual, bool):
            return False, "期望 integer，实际为 bool"
        if not isinstance(actual, py_type):
            return False, f"期望 {expect_type}，实际 {type(actual).__name__}"
    if isinstance(actual, dict) and isinstance(expected.get("properties"), dict):
        for key, sub in expected["properties"].items():
            if key not in actual:
                return False, f"缺少字段 {key}"
            ok, msg = _schema_matches(actual[key], sub)
            if not ok:
                return False, f"{key}.{msg}"
    if isinstance(actual, list) and isinstance(expected.get("items"), dict):
        for i, item in enumerate(actual[:20]):
            ok, msg = _schema_matches(item, expected["items"])
            if not ok:
                return False, f"[{i}].{msg}"
    return True, ""


def evaluate(
    assertions: list[dict[str, Any]],
    *,
    status_code: int | None,
    headers: dict[str, Any],
    body: str,
    json_body: Any,
    duration_ms: int,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for assertion in assertions or []:
        if not isinstance(assertion, dict):
            results.append({"passed": False, "message": "断言格式非法", "assertion": str(assertion)})
            continue
        kind = str(assertion.get("type", "")).lower()
        op = str(assertion.get("op", "eq"))
        expected = assertion.get("expected")
        result: dict[str, Any] = {
            "type": kind,
            "op": op,
            "expected": expected,
            "expression": assertion.get("path") or assertion.get("name") or kind,
            "passed": False,
            "message": "",
        }
        if kind in FORBIDDEN:
            result["message"] = "禁止执行自定义 Python 断言"
        elif kind not in SUPPORTED:
            result["message"] = f"不支持的断言类型 {kind}"
        elif kind == "status_code":
            result["actual"] = status_code
            result["passed"] = _compare(status_code, expected, op)
        elif kind == "response_time":
            result["actual"] = duration_ms
            result["passed"] = _compare(duration_ms, expected, op)
        elif kind == "contains":
            result["actual"] = body[:200]
            result["passed"] = str(expected) in body
        elif kind == "not_contains":
            result["actual"] = body[:200]
            result["passed"] = str(expected) not in body
        elif kind == "regex":
            result["actual"] = body[:200]
            result["passed"] = re.search(str(expected), body) is not None
        elif kind == "header":
            name = str(assertion.get("name") or assertion.get("path") or "")
            actual = next((v for k, v in headers.items() if k.lower() == name.lower()), None)
            result["actual"] = actual
            result["passed"] = _compare(actual, expected, op)
        elif kind in ("json_field", "jsonpath"):
            path = str(assertion.get("path") or "$")
            try:
                if path in ("$", "", "."):
                    actual = json_body
                else:
                    matches = jsonpath_parse(path).find(json_body)
                    actual = matches[0].value if len(matches) == 1 else ([m.value for m in matches] if matches else None)
            except Exception as exc:  # JSONPath 表达式非法
                actual = None
                result["message"] = f"JSONPath 解析失败: {exc}"
            result["actual"] = actual
            if not result["message"]:
                result["passed"] = _compare(actual, expected, op)
        elif kind == "schema":
            result["actual"] = str(type(json_body).__name__)
            ok, msg = _schema_matches(json_body, expected if isinstance(expected, dict) else {})
            result["passed"] = ok
            result["message"] = msg
        if not result["passed"] and not result["message"]:
            result["message"] = "断言未通过"
        if result["passed"]:
            result["message"] = "通过"
        results.append(result)
    return results
