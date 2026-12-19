"""端到端链路编排服务：主动录制 → 接口资产 → 参数关联 → 用例 → 场景 → 执行 → 报告。

与"只抓包"的区别：
  1. 主动调用目标接口（不再依赖浏览器装 CA 后才产生流量），真实请求/响应直接落为 HttpFlow；
  2. 流量归一化成 ApiEndpoint + ApiParameter + ApiSchema；
  3. 从登录响应提取 data.token，运行时注入执行上下文（凭据不落库）；
  4. 生成带业务断言的用例（正向/负向/鉴权/必带头/结构），而不是"待人工确认"的空壳；
  5. 生成登录→业务接口的场景（参数关联）、测试计划，调用执行引擎产出可追溯的执行记录与报告。

安全约定：
  - 录制流量中的 token / password / Authorization 一律脱敏后才入库；
  - 真实 token 与账号密码只在本次运行的内存上下文中传递（runner 的 extra_variables），不写入用例、环境或日志；
  - 所有外部请求经 debug_service.send 的 SSRF 白名单校验。
"""
from __future__ import annotations

import json
import re
import uuid
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from app.config import settings
from app.core.errors import AppError, ValidationAppError
from app.core.logging import get_logger
from app.db.base import utcnow
from app.db.models import (
    ApiEndpoint, BusinessScenario, CaptureSession, Environment, ExecutionResult,
    HttpFlow, Project, ScenarioStep, TestCase, TestExecution, TestSuite,
)
from app.executor.runner import execute as run_execution
from app.services import debug_service, flow_service
from app.utils.parser import extract_structure, flatten_params, normalize_path, query_params_of

logger = get_logger(__name__)

# 目标站点/接口路径/业务头全部来自配置（换产品只需改 .env 或系统配置，不改代码）
_BZ_URL = settings.BZ_BASE_URL if "://" in settings.BZ_BASE_URL else f"https://{settings.BZ_BASE_URL}"
BZ_HOST = urlsplit(_BZ_URL).hostname or ""
LOGIN_PATH = settings.PIPELINE_LOGIN_PATH
ACCOUNT_PATH = settings.PIPELINE_BIZ_PATH
CHAIN_CAPTURE_ID = settings.PIPELINE_CAPTURE_ID
CHAIN_PROJECT_CODE = settings.PIPELINE_PROJECT_CODE
CHAIN_SCENARIO_NAME = settings.PIPELINE_SCENARIO_NAME
CHAIN_SUITE_NAME = settings.PIPELINE_SUITE_NAME


def _parse_biz_headers() -> dict[str, str]:
    out: dict[str, str] = {}
    for pair in settings.PIPELINE_BIZ_HEADERS.split(","):
        if "=" in pair:
            key, value = pair.split("=", 1)
            if key.strip():
                out[key.strip()] = value.strip()
    return out


BIZ_HEADERS = _parse_biz_headers()
BASE_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "x-requested-with": "XMLHttpRequest",
    **BIZ_HEADERS,
}
SECRET_KEYS = {"password", "token", "authorization", "cookie", "secret", "access_token"}
_REDACT_JSON_RE = re.compile(
    r'(?i)("(?:token|password|authorization|access_token|secret)"\s*:\s*")[^"]*(")'
)


def _redact_text(text: str) -> str:
    return _REDACT_JSON_RE.sub(r"\1***REDACTED***\2", text or "")


def _redact_headers(headers: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in (headers or {}).items():
        out[str(k)] = "***REDACTED***" if str(k).lower() in SECRET_KEYS else str(v)
    return out


def _json_or_none(text: str) -> Any:
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        return None


def _jsonpath_value(data: Any, path: str) -> str:
    """按 $.a.b 形式的配置路径取值，避免把目标站点响应结构写死在代码里。"""
    node = data
    for part in (path or "").lstrip("$").strip(".").split("."):
        if not part or not isinstance(node, dict):
            return ""
        node = node.get(part)
    return "" if node is None else str(node)


def chain_project(db: Session, project_id: int | None) -> Project:
    """确定链路归属项目：显式指定 > 已有链路项目 > 新建。"""
    if project_id:
        project = db.get(Project, project_id)
        if project is None or project.is_deleted:
            raise ValidationAppError("项目不存在")
        return project
    existing = (
        db.query(Project)
        .filter(Project.code == CHAIN_PROJECT_CODE, Project.is_deleted.is_(False))
        .first()
    )
    if existing:
        return existing
    # 已有浏览器抓包的目标站点接口资产时复用其项目，避免资产搬家
    recorded = (
        db.query(ApiEndpoint)
        .filter(ApiEndpoint.host == BZ_HOST, ApiEndpoint.project_id.isnot(None),
                ApiEndpoint.is_deleted.is_(False))
        .order_by(ApiEndpoint.id)
        .first()
    )
    if recorded and recorded.project_id:
        owner = db.get(Project, recorded.project_id)
        if owner is not None and not owner.is_deleted:
            return owner
    project = Project(
        code=CHAIN_PROJECT_CODE,
        name=settings.PIPELINE_PROJECT_NAME,
        description=f"由一键链路自动创建：覆盖 {LOGIN_PATH} 到业务接口的完整测试闭环",
        owner="pipeline",
        status="active",
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


def chain_session(db: Session, project: Project) -> CaptureSession:
    """链路会话：固定 capture_id，保证重复运行只追加流量、不产生重复接口资产。"""
    session = (
        db.query(CaptureSession)
        .filter(CaptureSession.capture_id == CHAIN_CAPTURE_ID, CaptureSession.is_deleted.is_(False))
        .first()
    )
    if session is None:
        session = CaptureSession(
            name=settings.PIPELINE_SESSION_NAME,
            project_id=project.id,
            status="running",
            capture_id=CHAIN_CAPTURE_ID,
            started_at=utcnow(),
            config={"source": "pipeline", "domain_whitelist": [BZ_HOST], "filter_static": True},
        )
        db.add(session)
        db.commit()
        db.refresh(session)
    elif session.project_id != project.id:
        session.project_id = project.id
        db.add(session)
        db.commit()
    return session


def chain_environment(db: Session, project: Project) -> Environment:
    env = (
        db.query(Environment)
        .filter(Environment.project_id == project.id, Environment.name == settings.PIPELINE_ENV_NAME, Environment.is_deleted.is_(False))
        .first()
    )
    if env is None:
        env = Environment(
            project_id=project.id,
            name=settings.PIPELINE_ENV_NAME,
            base_url=f"https://{BZ_HOST}",
            description="链路测试默认环境；token 由登录接口运行时提取，不在此明文保存",
            is_default=True,
            variables={},
        )
        db.add(env)
        db.commit()
        db.refresh(env)
    return env


def resolve_credentials(user: str | None, password: str | None) -> tuple[str, str]:
    """凭据只从请求参数或进程环境变量获取，代码中不写死。"""
    final_user = (user or settings.BZ_USER or "").strip()
    final_password = password or settings.BZ_PASSWORD or ""
    if not final_user or not final_password:
        raise ValidationAppError(
            "未配置链路凭据：请在页面填写用户名/密码，或为后端进程设置 BZ_USER / BZ_PASSWORD 环境变量"
        )
    return final_user, final_password


def _base_url() -> str:
    return _BZ_URL.rstrip("/")


def _url(path: str) -> str:
    return f"{_base_url()}/{path.lstrip('/')}"


def _flow_payload(
    *,
    capture_id: str,
    method: str,
    final_url: str,
    request_headers: dict[str, str],
    request_body: str,
    response: dict[str, Any],
    duration_ms: int,
) -> dict[str, Any]:
    """把一次真实调用转换成采集插件同构的上报报文（敏感值已脱敏）。"""
    parsed = urlsplit(final_url)
    path = parsed.path or "/"
    template, segments = normalize_path(path)
    query = query_params_of(final_url)
    req_json = _json_or_none(request_body) if "json" in (request_headers.get("Content-Type") or "").lower() else None
    resp_json = _json_or_none(response.get("body") or "")

    params = flatten_params(query, "query") + flatten_params(req_json if isinstance(req_json, dict) else {}, "body")
    for p in params:
        p["required_inferred"] = False
        p["is_sensitive"] = str(p["name"]).split(".")[-1].lower() in SECRET_KEYS
        if p["is_sensitive"]:
            p["sample_value"] = "***REDACTED***"

    safe_req_headers = _redact_headers(request_headers)
    safe_resp_headers = _redact_headers(response.get("headers") or {})
    return {
        "flow_id": uuid.uuid4().hex,
        "capture_id": capture_id,
        "client_id": "pipeline",
        "method": method.upper(),
        "url": final_url,
        "host": parsed.hostname or BZ_HOST,
        "path": path,
        "path_template": template,
        "dynamic_segments": segments,
        "query_string": parsed.query,
        "query": query,
        "protocol": parsed.scheme,
        "http_version": "HTTP/1.1",
        "content_type": (request_headers.get("Content-Type") or "").split(";")[0],
        "request_headers": safe_req_headers,
        "request_body": _redact_text(request_body),
        "request_body_encoding": "text",
        "request_params": params,
        "request_structure": extract_structure(req_json) if req_json is not None else {},
        "response_status": response.get("status_code"),
        "response_headers": safe_resp_headers,
        "response_body": _redact_text(response.get("body") or ""),
        "response_body_encoding": "text",
        "response_structure": extract_structure(resp_json) if resp_json is not None else {},
        "request_size": len(request_body or ""),
        "response_size": len(response.get("body") or ""),
        "duration_ms": duration_ms,
        "started_at": utcnow().isoformat(),
        "finished_at": utcnow().isoformat(),
        "error_message": response.get("error") or "",
        "body_truncated": bool(response.get("body_truncated")),
        "redacted_fields": ["$.headers.Authorization", "$.body.password", "$.response.data.token"],
    }


def probe(
    db: Session,
    *,
    method: str,
    url: str,
    headers: dict[str, Any] | None = None,
    query: dict[str, Any] | None = None,
    body_type: str = "none",
    body: Any = None,
    capture_id: str = CHAIN_CAPTURE_ID,
    record: bool = True,
    variables: dict[str, str] | None = None,
    timeout: float = 15.0,
    environment_id: int | None = None,
) -> dict[str, Any]:
    """主动发起一次真实请求；record=True 时同步落库为流量 + 接口资产。"""
    response = debug_service.send(
        db,
        method=method,
        url=url,
        headers=headers or {},
        query=query or {},
        body_type=body_type,
        body=body,
        timeout=timeout,
        verify_ssl=True,
        environment_id=environment_id,
        extra_variables=variables or {},
    )
    result = dict(response)
    result["recorded"] = False
    if not record:
        return result
    if response.get("error"):
        # 网络失败也留痕，便于排查链路；接口资产不创建
        logger.warning("链路探测请求失败 %s %s: %s", method, url, response["error"])
    req_headers = debug_service.substitute(headers or {}, variables or {})
    req_body = debug_service.substitute(body, variables or {})
    body_text = "" if req_body is None else (
        json.dumps(req_body, ensure_ascii=False) if body_type == "json" else str(req_body)
    )
    payload = _flow_payload(
        capture_id=capture_id,
        method=method,
        final_url=str(response.get("request", {}).get("url") or url),
        request_headers={str(k): str(v) for k, v in req_headers.items()},
        request_body=body_text,
        response=response,
        duration_ms=int(response.get("duration_ms") or 0),
    )
    ingest = flow_service.ingest_batch(db, capture_id, [payload])
    result["flow_id"] = payload["flow_id"]
    result["ingest"] = ingest
    result["recorded"] = ingest.get("inserted", 0) > 0
    parsed = urlsplit(payload["url"])
    endpoint = (
        db.query(ApiEndpoint)
        .filter(
            ApiEndpoint.method == payload["method"],
            ApiEndpoint.host == payload["host"],
            ApiEndpoint.path_template == payload["path_template"],
            ApiEndpoint.is_deleted.is_(False),
        )
        .order_by(ApiEndpoint.id.desc())
        .first()
    )
    if endpoint:
        result["endpoint_id"] = endpoint.id
        result["endpoint_name"] = endpoint.name
    return result


def _assertions(*items: dict[str, Any]) -> list[dict[str, Any]]:
    return list(items)


def _upsert_case(db: Session, project: Project, spec: dict[str, Any]) -> tuple[TestCase, bool]:
    case = (
        db.query(TestCase)
        .filter(TestCase.case_no == spec["case_no"], TestCase.is_deleted.is_(False))
        .first()
    )
    created = case is None
    if case is None:
        case = TestCase(case_no=spec["case_no"], project_id=project.id, source="generated")
        db.add(case)
    for key in (
        "endpoint_id", "name", "precondition", "method", "path", "request_config",
        "expected_status", "expected_response", "assertions", "priority", "case_type",
        "expected_confirmed", "enabled", "notes",
    ):
        if key in spec:
            setattr(case, key, spec[key])
    db.flush()
    return case, created


def _case_specs(db: Session, project: Project) -> list[dict[str, Any]]:
    """基于真实录制响应设计的业务断言，非模板化的"待确认"用例。"""
    endpoints = {
        (e.method, e.path_template): e
        for e in db.query(ApiEndpoint)
        .filter(ApiEndpoint.project_id == project.id, ApiEndpoint.is_deleted.is_(False))
        .all()
    }
    login_ep = endpoints.get(("POST", LOGIN_PATH))
    account_ep = endpoints.get(("POST", ACCOUNT_PATH))

    def cfg(path: str, *, body: Any = None, headers: dict[str, str] | None = None,
            body_type: str = "json") -> dict[str, Any]:
        return {
            "method": "POST", "scheme": "https", "host": BZ_HOST, "path": path,
            "headers": dict(headers if headers is not None else BASE_HEADERS),
            "query": {}, "body_type": body_type,
            "body": body if body is not None else {}, "timeout": 15,
        }

    login_body = {"isRememberPwd": 1, "userName": "{{BZ_USER}}", "password": "{{BZ_PASSWORD}}"}
    specs: list[dict[str, Any]] = [
        {
            "case_no": "TC-CHAIN-LOGIN-001", "endpoint_id": login_ep.id if login_ep else None,
            "name": "登录·正确账号密码返回 token", "method": "POST", "path": LOGIN_PATH,
            "precondition": "测试账号可用；凭据由运行时上下文或进程环境变量注入",
            "request_config": {
                **cfg(LOGIN_PATH, body=login_body),
                "extract": [{"name": "token", "source": "jsonpath", "path": settings.PIPELINE_TOKEN_PATH}],
            },
            "expected_status": 200,
            "expected_response": "code=000000，data.token 非空，msg=操作成功",
            "assertions": _assertions(
                {"type": "status_code", "op": "eq", "expected": 200},
                {"type": "json_field", "path": "$.code", "op": "eq", "expected": "000000"},
                {"type": "json_field", "path": "$.msg", "op": "eq", "expected": "操作成功"},
                {"type": "json_field", "path": "$.data.token", "op": "exists", "expected": True},
                {"type": "response_time", "op": "lt", "expected": 10000},
            ),
            "priority": "P0", "case_type": "normal", "expected_confirmed": True,
            "enabled": True, "notes": "依据真实登录响应设计；凭据用运行时变量，不入库",
        },
        {
            "case_no": "TC-CHAIN-LOGIN-002", "endpoint_id": login_ep.id if login_ep else None,
            "name": "登录·错误密码返回 100008", "method": "POST", "path": LOGIN_PATH,
            "precondition": "无",
            "request_config": cfg(LOGIN_PATH, body={"isRememberPwd": 1, "userName": "{{BZ_USER}}", "password": "__invalid_password__"}),
            "expected_status": 200,
            "expected_response": "code=100008 账号或密码错误，success=false",
            "assertions": _assertions(
                {"type": "status_code", "op": "eq", "expected": 200},
                {"type": "json_field", "path": "$.code", "op": "eq", "expected": "100008"},
                {"type": "json_field", "path": "$.success", "op": "eq", "expected": False},
            ),
            "priority": "P1", "case_type": "negative", "expected_confirmed": True,
            "enabled": True, "notes": "负向用例：错误密码",
        },
        {
            "case_no": "TC-CHAIN-LOGIN-003", "endpoint_id": login_ep.id if login_ep else None,
            "name": "登录·响应结构与 userId 校验", "method": "POST", "path": LOGIN_PATH,
            "precondition": "测试账号可用",
            "request_config": cfg(LOGIN_PATH, body=login_body),
            "expected_status": 200,
            "expected_response": "data 为 object，包含 userId / userName / token",
            "assertions": _assertions(
                {"type": "status_code", "op": "eq", "expected": 200},
                {"type": "schema", "op": "eq", "expected": {
                    "type": "object",
                    "properties": {"code": {"type": "string"}, "msg": {"type": "string"},
                                   "data": {"type": "object"}},
                }},
                {"type": "json_field", "path": "$.data.userId", "op": "exists", "expected": True},
                {"type": "json_field", "path": "$.data.userName", "op": "exists", "expected": True},
            ),
            "priority": "P1", "case_type": "schema", "expected_confirmed": True,
            "enabled": True, "notes": "依据真实登录响应的结构基线；不含变量占位断言",
        },
    ]

    if account_ep:
        specs += [
            {
                "case_no": "TC-CHAIN-ACCOUNT-001", "endpoint_id": account_ep.id,
                "name": "业务接口·携带登录 token 查询账号信息", "method": "POST", "path": ACCOUNT_PATH,
                "precondition": "已执行登录并提取 data.token（运行时变量 {{token}}）",
                "request_config": cfg(ACCOUNT_PATH, headers={**BASE_HEADERS, "Authorization": "{{token}}"}),
                "expected_status": 200,
                "expected_response": "code=000000，data 为账号机构列表",
                "assertions": _assertions(
                    {"type": "status_code", "op": "eq", "expected": 200},
                    {"type": "json_field", "path": "$.code", "op": "eq", "expected": "000000"},
                    {"type": "json_field", "path": "$.data", "op": "exists", "expected": True},
                ),
                "priority": "P0", "case_type": "normal", "expected_confirmed": True,
                "enabled": True, "notes": "验证登录 → 业务接口的鉴权链路（Authorization 直接为 token 值）",
            },
            {
                "case_no": "TC-CHAIN-ACCOUNT-002", "endpoint_id": account_ep.id,
                "name": "业务接口·未携带 token 返回 100001", "method": "POST", "path": ACCOUNT_PATH,
                "precondition": "无",
                "request_config": cfg(ACCOUNT_PATH, headers=BASE_HEADERS),
                "expected_status": 200,
                "expected_response": "code=100001 用户未登录或登录已失效",
                "assertions": _assertions(
                    {"type": "status_code", "op": "eq", "expected": 200},
                    {"type": "json_field", "path": "$.code", "op": "eq", "expected": "100001"},
                ),
                "priority": "P1", "case_type": "permission", "expected_confirmed": True,
                "enabled": True, "notes": "鉴权负向用例",
            },
            {
                "case_no": "TC-CHAIN-ACCOUNT-003", "endpoint_id": account_ep.id,
                "name": "业务接口·缺失 source 头返回 000001", "method": "POST", "path": ACCOUNT_PATH,
                "precondition": "已获取 token；本用例故意去掉 source 必带头",
                "request_config": cfg(
                    ACCOUNT_PATH,
                    headers={"Content-Type": "application/json", "clienttype": "1",
                             "orgtype": "1", "Authorization": "{{token}}"},
                ),
                "expected_status": 200,
                "expected_response": "code=000001 系统错误（缺 source:2 必带头）",
                "assertions": _assertions(
                    {"type": "status_code", "op": "eq", "expected": 200},
                    {"type": "json_field", "path": "$.code", "op": "eq", "expected": "000001"},
                ),
                "priority": "P1", "case_type": "negative", "expected_confirmed": True,
                "enabled": True, "notes": "固化实战铁律：缺 source:2 必返回系统错误，不要误判为 token 失效",
            },
        ]

    # 已录制接口（浏览器抓包得到的资产）也要纳入回归：冒烟断言 HTTP 200 + 存在业务码
    for (method, template), ep in endpoints.items():
        if template in (LOGIN_PATH, ACCOUNT_PATH) or method != "GET":
            continue
        is_html_page = template == "/"
        smoke_assertions = [{"type": "status_code", "op": "eq", "expected": 200}]
        if not is_html_page:
            smoke_assertions.append({"type": "json_field", "path": "$.code", "op": "exists", "expected": True})
        specs.append({
            "case_no": f"TC-CHAIN-SMOKE-{ep.id:05d}", "endpoint_id": ep.id,
            "name": f"已录制接口冒烟·{template.rsplit('/', 1)[-1]}", "method": method, "path": template,
            "precondition": "接口资产来自真实抓包；带登录 token 与业务头回放",
            "request_config": {
                "method": method, "scheme": "https", "host": BZ_HOST, "path": template,
                "headers": {**BASE_HEADERS, "Authorization": "{{token}}"},
                "query": {}, "body_type": "none", "body": None, "timeout": 15,
            },
            "expected_status": 200,
            "expected_response": "HTTP 200 且返回体含业务码 code（具体业务码记录下来供分析，不作为失败判据）",
            "assertions": smoke_assertions,
            "priority": "P2", "case_type": "smoke", "expected_confirmed": True,
            "enabled": True,
            "notes": "冒烟：HTML 首页只校验 HTTP 200；接口校验业务码存在，系统错误 000001 会在报告中留痕",
        })
    return specs


def build_scenario(db: Session, project: Project, token: str) -> BusinessScenario:
    """登录 → 提取 token → 业务接口，场景级参数关联（token 不落库）。"""
    scenario = (
        db.query(BusinessScenario)
        .filter(BusinessScenario.name == CHAIN_SCENARIO_NAME, BusinessScenario.is_deleted.is_(False))
        .first()
    )
    if scenario is None:
        scenario = BusinessScenario(
            project_id=project.id, name=CHAIN_SCENARIO_NAME,
            description="登录取 token → 注入 Authorization → 查询账号信息，验证端到端参数关联",
            status="active",
        )
        db.add(scenario)
        db.flush()
    for step in db.query(ScenarioStep).filter(ScenarioStep.scenario_id == scenario.id).all():
        db.delete(step)
    db.flush()

    login_cfg = {
        "method": "POST", "scheme": "https", "host": BZ_HOST, "path": LOGIN_PATH,
        "headers": dict(BASE_HEADERS), "query": {}, "body_type": "json",
        "body": {"isRememberPwd": 1, "userName": "{{BZ_USER}}", "password": "{{BZ_PASSWORD}}"},
        "extract": [{"name": "token", "source": "jsonpath", "path": settings.PIPELINE_TOKEN_PATH}],
    }
    account_cfg = {
        "method": "POST", "scheme": "https", "host": BZ_HOST, "path": ACCOUNT_PATH,
        "headers": {**BASE_HEADERS, "Authorization": "{{token}}"},
        "query": {}, "body_type": "json", "body": {},
    }
    db.add(ScenarioStep(
        scenario_id=scenario.id, order_no=1, name="登录获取 Token",
        request_config=login_cfg,
        extract_config={"rules": login_cfg["extract"]},
        assert_config=[
            {"type": "status_code", "op": "eq", "expected": 200},
            {"type": "json_field", "path": "$.code", "op": "eq", "expected": "000000"},
            {"type": "json_field", "path": "$.data.token", "op": "exists", "expected": True},
        ],
    ))
    db.add(ScenarioStep(
        scenario_id=scenario.id, order_no=2, name="携带 Token 查询账号信息",
        request_config=account_cfg, extract_config={},
        assert_config=[
            {"type": "status_code", "op": "eq", "expected": 200},
            {"type": "json_field", "path": "$.code", "op": "eq", "expected": "000000"},
            {"type": "json_field", "path": "$.data", "op": "exists", "expected": True},
        ],
    ))
    db.commit()
    db.refresh(scenario)
    return scenario


def build_suite(db: Session, project: Project, env: Environment, cases: list[TestCase],
                scenario: BusinessScenario) -> TestSuite:
    suite = (
        db.query(TestSuite)
        .filter(TestSuite.name == CHAIN_SUITE_NAME, TestSuite.is_deleted.is_(False))
        .first()
    )
    if suite is None:
        suite = TestSuite(project_id=project.id, name=CHAIN_SUITE_NAME, description="一键链路自动维护的回归计划")
        db.add(suite)
    suite.environment_id = env.id
    suite.case_ids = [c.id for c in cases]
    suite.scenario_ids = [scenario.id]
    suite.enabled = True
    db.commit()
    db.refresh(suite)
    return suite


def _execution_brief(db: Session, execution: TestExecution) -> dict[str, Any]:
    rows = (
        db.query(ExecutionResult)
        .filter(ExecutionResult.execution_id == execution.id, ExecutionResult.is_deleted.is_(False))
        .order_by(ExecutionResult.id)
        .all()
    )
    return {
        "id": execution.id, "execution_no": execution.execution_no,
        "status": execution.status, "total": execution.total,
        "passed": execution.passed, "failed": execution.failed,
        "errored": execution.errored, "pass_rate": execution.pass_rate,
        "results": [
            {"case_no": r.case_no, "case_name": r.case_name, "status": r.status,
             "status_code": r.status_code, "duration_ms": r.duration_ms,
             "error_message": r.error_message, "extracted_vars": r.extracted_vars,
             "assertion_details": r.assertion_details}
            for r in rows
        ],
    }


def chain_target() -> dict[str, Any]:
    """链路目标配置：页面文案全部取自此处，换产品无需改前端。"""
    return {
        "target": {
            "name": settings.PIPELINE_TARGET_NAME,
            "base_url": _base_url(),
            "host": BZ_HOST,
            "login_path": LOGIN_PATH,
            "biz_path": ACCOUNT_PATH,
            "biz_headers": dict(BIZ_HEADERS),
        }
    }


def overview(db: Session) -> dict[str, Any]:
    """链路现状：项目 / 环境 / 接口资产 / 用例 / 场景 / 最近执行。"""
    project = (
        db.query(Project)
        .filter(Project.code == CHAIN_PROJECT_CODE, Project.is_deleted.is_(False))
        .first()
    )
    if project is None:
        # 链路可能复用了已有抓包资产所在项目（按当前目标站点域名匹配）
        recorded = (
            db.query(ApiEndpoint)
            .filter(ApiEndpoint.host == BZ_HOST, ApiEndpoint.project_id.isnot(None),
                    ApiEndpoint.is_deleted.is_(False))
            .order_by(ApiEndpoint.id)
            .first()
        )
        if recorded and recorded.project_id:
            project = db.get(Project, recorded.project_id)
    if project is None or project.is_deleted:
        return {**chain_target(), "initialized": False, "chain_cases": 0,
                "chain_endpoints": 0, "executions": 0}
    endpoints = (
        db.query(ApiEndpoint)
        .filter(ApiEndpoint.project_id == project.id, ApiEndpoint.is_deleted.is_(False))
        .count()
    )
    cases = (
        db.query(TestCase)
        .filter(TestCase.project_id == project.id, TestCase.case_no.like("TC-CHAIN-%"),
                TestCase.is_deleted.is_(False))
        .count()
    )
    executions = (
        db.query(TestExecution)
        .filter(TestExecution.project_id == project.id, TestExecution.is_deleted.is_(False))
        .order_by(TestExecution.id.desc())
        .limit(5)
        .all()
    )
    login_ep = (
        db.query(ApiEndpoint)
        .filter(ApiEndpoint.project_id == project.id, ApiEndpoint.path_template == LOGIN_PATH,
                ApiEndpoint.is_deleted.is_(False))
        .first()
    )
    return {
        **chain_target(),
        "initialized": True,
        "project": {"id": project.id, "name": project.name, "code": project.code},
        "environment_id": (chain_environment(db, project).id),
        "login_endpoint_id": login_ep.id if login_ep else None,
        "chain_endpoints": endpoints,
        "chain_cases": cases,
        "executions": len(executions),
        "recent": [
            {"id": e.id, "execution_no": e.execution_no, "status": e.status,
             "pass_rate": e.pass_rate, "started_at": e.started_at}
            for e in executions
        ],
    }


def run_chain(
    db: Session,
    *,
    project_id: int | None = None,
    user: str | None = None,
    password: str | None = None,
    mode: str = "full",
) -> dict[str, Any]:
    """一键完整链路。mode=record 只做到录制+资产；mode=full 继续用例/场景/执行/报告。"""
    if mode not in ("record", "full"):
        raise ValidationAppError("mode 必须是 record 或 full")
    username, secret = resolve_credentials(user, password)
    project = chain_project(db, project_id)
    session = chain_session(db, project)
    env = chain_environment(db, project)

    steps: list[dict[str, Any]] = []
    def step(name: str, status: str, detail: Any) -> None:
        steps.append({"name": name, "status": status, "detail": detail})

    runtime_vars = {"BZ_USER": username, "BZ_PASSWORD": secret}
    # ① 主动录制登录接口（真实请求/响应落库为流量 + 接口资产）
    login_result = probe(
        db, method="POST", url=_url(LOGIN_PATH), headers=dict(BASE_HEADERS),
        body_type="json",
        body={"isRememberPwd": 1, "userName": "{{BZ_USER}}", "password": "{{BZ_PASSWORD}}"},
        capture_id=session.capture_id, record=True, variables=runtime_vars,
    )
    login_json = _json_or_none(login_result.get("body") or "")
    token = _jsonpath_value(login_json, settings.PIPELINE_TOKEN_PATH)
    if not token:
        raise AppError(
            f"登录未取到 token（code={login_json.get('code') if isinstance(login_json, dict) else '无响应'}），"
            "链路终止：请核对凭据或网络/白名单配置",
            code=502, http_status=400,
        )
    runtime_vars["token"] = token
    step("主动录制登录接口", "success", {
        "flow_id": login_result.get("flow_id"), "endpoint_id": login_result.get("endpoint_id"),
        "status_code": login_result.get("status_code"), "duration_ms": login_result.get("duration_ms"),
        "ingest": login_result.get("ingest"),
    })

    # ② 携带 token 主动录制业务接口，验证鉴权链路
    account_result = probe(
        db, method="POST", url=_url(ACCOUNT_PATH),
        headers={**BASE_HEADERS, "Authorization": "{{token}}"},
        body_type="json", body={}, capture_id=session.capture_id,
        record=True, variables=runtime_vars,
    )
    account_json = _json_or_none(account_result.get("body") or "")
    step("录制业务接口并归一化", "success", {
        "flow_id": account_result.get("flow_id"), "endpoint_id": account_result.get("endpoint_id"),
        "status_code": account_result.get("status_code"),
        "code": account_json.get("code") if isinstance(account_json, dict) else None,
        "token_extracted": True,
    })

    # ③ 统计同项目下浏览器抓包得到的接口资产，一并纳入回归范围
    recorded_count = (
        db.query(ApiEndpoint)
        .filter(ApiEndpoint.project_id == project.id, ApiEndpoint.is_deleted.is_(False))
        .count()
    )
    step("复用已录制接口资产", "success", {"recorded_endpoints": recorded_count})

    result: dict[str, Any] = {
        **chain_target(),
        "project": {"id": project.id, "name": project.name},
        "environment_id": env.id,
        "capture_session_id": session.id,
        "login_endpoint_id": login_result.get("endpoint_id"),
        "account_endpoint_id": account_result.get("endpoint_id"),
        "steps": steps,
        "mode": mode,
    }
    if mode == "record":
        return result

    # ④ 生成有业务依据的用例
    cases: list[TestCase] = []
    created_count = 0
    for spec in _case_specs(db, project):
        case, created = _upsert_case(db, project, spec)
        cases.append(case)
        created_count += 1 if created else 0
    db.commit()
    step("生成用例与业务断言", "success", {"total": len(cases), "created": created_count})

    # ⑤ 场景（参数关联）与测试计划
    scenario = build_scenario(db, project, token)
    suite = build_suite(db, project, env, cases, scenario)
    step("编排场景与测试计划", "success", {"scenario_id": scenario.id, "suite_id": suite.id,
                                    "steps": len(scenario.steps)})

    # ⑥ 执行：用例批次 + 场景批次；token 仅通过内存上下文注入
    case_execution = run_execution(
        db, project_id=project.id, environment_id=env.id,
        case_ids=[c.id for c in cases], trigger="pipeline", extra_variables=runtime_vars,
    )
    scenario_execution = run_execution(
        db, project_id=project.id, environment_id=env.id,
        scenario_id=scenario.id, trigger="pipeline", extra_variables=runtime_vars,
    )
    brief_case = _execution_brief(db, case_execution)
    brief_scenario = _execution_brief(db, scenario_execution)
    step("执行用例与场景", "success" if brief_case["failed"] == 0 and brief_scenario["failed"] == 0 else "warning", {
        "cases": {k: brief_case[k] for k in ("id", "execution_no", "total", "passed", "failed", "pass_rate")},
        "scenario": {k: brief_scenario[k] for k in ("id", "execution_no", "total", "passed", "failed", "pass_rate")},
    })
    step("生成执行报告", "success", {"report_ids": [case_execution.id, scenario_execution.id]})

    result.update({
        "cases": {"total": len(cases), "created": created_count},
        "scenario_id": scenario.id,
        "suite_id": suite.id,
        "executions": [brief_case, brief_scenario],
        "summary": {
            "total": brief_case["total"] + brief_scenario["total"],
            "passed": brief_case["passed"] + brief_scenario["passed"],
            "failed": brief_case["failed"] + brief_scenario["failed"],
            "errored": brief_case["errored"] + brief_scenario["errored"],
        },
    })
    return result


def record_request(
    db: Session,
    *,
    project_id: int | None,
    method: str,
    url: str,
    headers: dict[str, Any] | None,
    query: dict[str, Any] | None,
    body_type: str,
    body: Any,
    variables: dict[str, str] | None,
    timeout: float,
) -> dict[str, Any]:
    """调试页/外部调用：主动请求一个接口并录制成接口资产。"""
    project = chain_project(db, project_id)
    session = chain_session(db, project)
    env = chain_environment(db, project)
    result = probe(
        db, method=method, url=url, headers=headers, query=query,
        body_type=body_type, body=body, capture_id=session.capture_id,
        record=True, variables=variables, timeout=timeout, environment_id=env.id,
    )
    return {
        "project_id": project.id, "session_id": session.id,
        "endpoint_id": result.get("endpoint_id"), "flow_id": result.get("flow_id"),
        "status_code": result.get("status_code"), "duration_ms": result.get("duration_ms"),
        "body": result.get("body"), "headers": result.get("headers"),
        "error": result.get("error"), "ingest": result.get("ingest"),
    }
