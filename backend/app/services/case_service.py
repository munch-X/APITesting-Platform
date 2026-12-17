"""从接口资产生成候选测试用例。

重要原则：抓包只能证明"某参数出现过"，不能证明业务必填规则；
所有自动生成的预期结果都标记 expected_confirmed=False（待人工确认）。
"""
from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.db.models import ApiEndpoint, ApiParameter, HttpFlow, TestCase

CASE_TEMPLATES: list[tuple[str, str, str]] = [
    ("normal", "正常场景", "P1"),
    ("missing_required", "必填参数缺失", "P1"),
    ("wrong_type", "参数类型错误", "P2"),
    ("boundary", "参数边界值", "P2"),
    ("empty_value", "空值", "P2"),
    ("special_chars", "特殊字符", "P3"),
    ("permission", "未携带鉴权", "P1"),
    ("token_invalid", "Token失效", "P1"),
    ("response_structure", "响应结构校验", "P2"),
]


def get_endpoint(db: Session, endpoint_id: int) -> ApiEndpoint:
    ep = (
        db.query(ApiEndpoint)
        .filter(ApiEndpoint.id == endpoint_id, ApiEndpoint.is_deleted.is_(False))
        .first()
    )
    if ep is None:
        raise NotFoundError("接口资产不存在")
    return ep


def typed_sample(param: ApiParameter) -> Any:
    """根据推断类型构造一个安全样本值。"""
    raw = (param.sample_value or "").strip()
    t = param.data_type
    if t == "integer":
        try:
            return int(raw)
        except ValueError:
            return 1
    if t == "number":
        try:
            return float(raw)
        except ValueError:
            return 1.0
    if t == "boolean":
        return raw.lower() in ("true", "1", "yes")
    if t == "object":
        return {}
    if t == "array":
        return []
    return raw or "string"


def path_samples(endpoint: ApiEndpoint) -> dict[str, Any]:
    """为 {id}/{uuid}/{hex} 生成占位值。"""
    params = [p for p in endpoint.parameters if not p.is_deleted]
    values: dict[str, Any] = {}
    for name in re.findall(r"\{([^}]+)\}", endpoint.path_template):
        if name in values:
            continue
        param = next((p for p in params if p.location == "path" and p.name == name), None)
        if param:
            values[name] = typed_sample(param)
        elif name == "uuid":
            values[name] = "00000000-0000-4000-8000-000000000001"
        elif name == "hex":
            values[name] = "a" * 32
        else:
            values[name] = 1
    return values


def scheme_from_flows(db: Session, endpoint: ApiEndpoint) -> str:
    flow = (
        db.query(HttpFlow)
        .filter(HttpFlow.endpoint_id == endpoint.id, HttpFlow.is_deleted.is_(False))
        .order_by(HttpFlow.created_at.desc())
        .first()
    )
    return "http" if flow and flow.protocol in ("http", "ws") else "https"


def build_request_config(endpoint: ApiEndpoint, scheme: str = "https") -> dict[str, Any]:
    params = [p for p in endpoint.parameters if not p.is_deleted]
    query = {
        p.name: p.sample_value
        for p in params
        if p.location == "query" and p.sample_value
    }
    body = {p.name: typed_sample(p) for p in params if p.location == "body"}
    path = endpoint.path_template
    for name, value in path_samples(endpoint).items():
        path = path.replace("{" + name + "}", str(value))
    return {
        "method": endpoint.method,
        "scheme": scheme,
        "host": endpoint.host,
        "path": path,
        "path_template": endpoint.path_template,
        "query": query,
        "headers": {"Content-Type": "application/json"} if body else {},
        "body_type": "json" if body else "none",
        "body": body,
    }


def expected_status_from_flows(db: Session, endpoint: ApiEndpoint) -> int:
    flow = (
        db.query(HttpFlow)
        .filter(
            HttpFlow.endpoint_id == endpoint.id,
            HttpFlow.response_status.isnot(None),
            HttpFlow.is_deleted.is_(False),
        )
        .order_by(HttpFlow.created_at.desc())
        .first()
    )
    if flow and 200 <= flow.response_status < 400:
        return flow.response_status
    return 200


def generate_from_endpoint(
    db: Session, endpoint_id: int, creator: str = "system"
) -> list[TestCase]:
    endpoint = get_endpoint(db, endpoint_id)
    params = [p for p in endpoint.parameters if not p.is_deleted]
    base = build_request_config(endpoint, scheme_from_flows(db, endpoint))
    base_status = expected_status_from_flows(db, endpoint)
    body_params = [p for p in endpoint.parameters if p.location == "body" and not p.is_deleted]
    other_params = [
        p for p in endpoint.parameters
        if p.location in ("query", "path", "header") and not p.is_deleted
    ]

    created: list[TestCase] = []
    for index, (case_type, label, priority) in enumerate(CASE_TEMPLATES, start=1):
        case_no = f"TC-{endpoint.id:05d}-{index:03d}"
        if db.query(TestCase.id).filter(TestCase.case_no == case_no).first():
            continue

        config = json.loads(json.dumps(base))
        assertions: list[dict[str, Any]] = [
            {"type": "status_code", "op": "eq", "expected": base_status}
        ]
        expected_response = "与正常响应结构一致（待业务确认）"

        if case_type == "missing_required":
            target = next((p for p in params if p.required_confirmed or p.required_inferred), None)
            if target is None:
                continue
            if target.location == "body":
                config["body"].pop(target.name, None)
            else:
                config["query"].pop(target.name, None)
            assertions[0]["expected"] = 400
            expected_response = "预期返回参数校验错误（待业务确认）"
        elif case_type == "wrong_type":
            if body_params:
                config["body"][body_params[0].name] = {"__wrong_type__": True}
            elif other_params:
                config["query"][other_params[0].name] = {"__wrong_type__": True}
            else:
                continue
            assertions[0]["expected"] = 400
            expected_response = "预期返回参数类型错误（待业务确认）"
        elif case_type == "boundary":
            value = "A" * 1024
            if body_params:
                config["body"][body_params[0].name] = value
            elif other_params:
                config["query"][other_params[0].name] = value
            else:
                continue
            assertions.append({"type": "response_time", "op": "lt", "expected": 10000})
        elif case_type == "empty_value":
            if body_params:
                config["body"][body_params[0].name] = ""
            elif other_params:
                config["query"][other_params[0].name] = ""
        elif case_type == "special_chars":
            value = "<script>alert('xss')</script> & ' \" \\ /"
            if body_params:
                config["body"][body_params[0].name] = value
            elif other_params:
                config["query"][other_params[0].name] = value
        elif case_type == "permission":
            config["headers"] = {}
            assertions[0]["expected"] = 401
            expected_response = "预期未授权（待业务确认）"
        elif case_type == "token_invalid":
            config["headers"]["Authorization"] = "Bearer invalid-token-for-test"
            assertions[0]["expected"] = 401
            expected_response = "预期 Token 失效（待业务确认）"
        elif case_type == "response_structure":
            assertions.append({"type": "json_field", "path": "$", "op": "exists", "expected": True})

        case = TestCase(
            case_no=case_no,
            project_id=endpoint.project_id,
            endpoint_id=endpoint.id,
            name=f"{endpoint.method} {endpoint.path_template} - {label}",
            precondition=f"接口资产 #{endpoint.id} 存在；目标环境可用",
            method=endpoint.method,
            path=config["path"],
            request_config=config,
            expected_status=assertions[0]["expected"],
            expected_response=expected_response,
            assertions=assertions,
            priority=priority,
            case_type=case_type,
            expected_confirmed=False,
            enabled=True,
            source="generated",
            notes=f"自动生成，path样本={path_samples(endpoint)}",
        )
        db.add(case)
        created.append(case)
    db.commit()
    return created
