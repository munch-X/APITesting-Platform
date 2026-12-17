"""Pytest/HTTPX 风格执行引擎：单用例、批量、场景编排、参数关联、断言。"""
from __future__ import annotations

import json
import re
import statistics
import uuid
from datetime import datetime
from typing import Any

from jsonpath_ng import parse as jsonpath_parse
from sqlalchemy.orm import Session

from app.config import settings
from app.core.errors import ForbiddenError
from app.core.logging import get_logger
from app.db.base import utcnow
from app.db.models import (
    BusinessScenario, Environment, ExecutionLog, ExecutionResult,
    TestCase, TestExecution, TestSuite,
)
from app.executor.assertions import evaluate
from app.services import debug_service

logger = get_logger(__name__)


def _log(db: Session, execution_id: int, level: str, message: str, case_id: int | None = None,
         context: dict[str, Any] | None = None) -> None:
    db.add(
        ExecutionLog(
            execution_id=execution_id, case_id=case_id, level=level,
            message=message[:2000], context=context or {},
        )
    )


def build_url(config: dict[str, Any]) -> str:
    host = str(config.get("host") or "")
    path = str(config.get("path") or "")
    if not path.startswith("/"):
        path = "/" + path
    if host:
        scheme = config.get("scheme") or "https"
        return f"{scheme}://{host}{path}"
    base = str(config.get("base_url") or "")
    return base.rstrip("/") + path if base else path


def extract_variables(config: dict[str, Any], status_code: int | None, headers: dict[str, Any],
                      body: str, json_body: Any) -> dict[str, Any]:
    extracted: dict[str, Any] = {}
    for item in config.get("extract") or []:
        if not isinstance(item, dict) or not item.get("name"):
            continue
        name = str(item["name"])
        source = str(item.get("source", "jsonpath"))
        path = str(item.get("path", ""))
        try:
            if source == "jsonpath":
                matches = jsonpath_parse(path).find(json_body) if path not in ("$", "") else [json_body]
                value = matches[0].value if matches else None
            elif source == "header":
                value = next((v for k, v in headers.items() if k.lower() == path.lower()), None)
            elif source == "regex":
                match = re.search(path, body)
                value = match.group(1) if match and match.groups() else (match.group(0) if match else None)
            elif source == "body":
                value = body[:2000]
            elif source == "status_code":
                value = status_code
            else:
                continue
            if value is not None:
                extracted[name] = value
        except Exception as exc:  # 提取失败不应中断执行，但会记录
            extracted[name] = None
            logger.debug("变量提取失败 %s: %s", name, exc)
    return extracted


def _json_or_none(text: str) -> Any:
    if not text:
        return None
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        return None


def _execute_request(
    db: Session, config: dict[str, Any], environment_id: int | None,
    variables: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    result = debug_service.send(
        db,
        method=str(config.get("method") or "GET"),
        url=build_url(config),
        headers=config.get("headers") or {},
        query=config.get("query") or {},
        body_type=str(config.get("body_type") or "none"),
        body=config.get("body"),
        timeout=float(config.get("timeout") or 10),
        verify_ssl=bool(config.get("verify_ssl", True)),
        environment_id=environment_id,
        extra_variables={k: str(v) for k, v in variables.items()},
    )
    json_body = _json_or_none(result.get("body") or "")
    assertion_results = evaluate(
        config.get("assertions") or [],
        status_code=result.get("status_code"),
        headers=result.get("headers") or {},
        body=result.get("body") or "",
        json_body=json_body,
        duration_ms=int(result.get("duration_ms") or 0),
    )
    if result.get("error"):
        assertion_results.append(
            {"type": "transport", "passed": False, "expected": "请求成功", "actual": result["error"],
             "message": "网络或 SSRF 校验失败"}
        )
    extracted = extract_variables(
        config, result.get("status_code"), result.get("headers") or {},
        result.get("body") or "", json_body,
    )
    return result, assertion_results, extracted


def _summarize(results: list[ExecutionResult]) -> tuple[int, int, int, int, float, float]:
    durations = [r.duration_ms for r in results if r.status in ("passed", "failed")]
    passed = sum(1 for r in results if r.status == "passed")
    failed = sum(1 for r in results if r.status == "failed")
    errored = sum(1 for r in results if r.status == "error")
    skipped = sum(1 for r in results if r.status == "skipped")
    total = len(results)
    p95 = 0.0
    if durations:
        ordered = sorted(durations)
        p95 = float(ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))])
    rate = round(passed / total * 100, 2) if total else 0.0
    return passed, failed, errored, skipped, rate, p95


def execute(
    db: Session,
    *,
    project_id: int | None,
    environment_id: int | None,
    case_ids: list[int] | None = None,
    scenario_id: int | None = None,
    suite_id: int | None = None,
    trigger: str = "manual",
    extra_variables: dict[str, Any] | None = None,
) -> TestExecution:
    execution = TestExecution(
        execution_no=f"EX-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}",
        project_id=project_id,
        environment_id=environment_id,
        suite_id=suite_id,
        trigger=trigger,
        status="running",
        started_at=utcnow(),
    )
    db.add(execution)
    db.commit()
    db.refresh(execution)

    environment = db.get(Environment, environment_id) if environment_id else None
    variables: dict[str, Any] = {}
    if environment and environment.variables:
        variables.update(environment.variables)
    # 运行时上下文（登录 token、账号密码等敏感值）只存在于内存，不落库
    if extra_variables:
        variables.update(extra_variables)
    # 手动从「测试执行」发起链路用例时，凭据由进程环境变量兜底，仍不写入用例
    if settings.BZ_USER and "BZ_USER" not in variables:
        variables["BZ_USER"] = settings.BZ_USER
    if settings.BZ_PASSWORD and "BZ_PASSWORD" not in variables:
        variables["BZ_PASSWORD"] = settings.BZ_PASSWORD

    cases: list[TestCase] = []
    if case_ids:
        cases = (
            db.query(TestCase)
            .filter(TestCase.id.in_(case_ids), TestCase.enabled.is_(True), TestCase.is_deleted.is_(False))
            .all()
        )
        # 按调用方传入的顺序执行：登录取 token 的用例必须排在依赖它的用例之前，
        # 保证参数关联在「测试执行」页手动选择用例时同样生效。
        order = {cid: idx for idx, cid in enumerate(case_ids)}
        cases.sort(key=lambda c: order.get(c.id, len(order)))
    elif suite_id:
        suite = db.get(TestSuite, suite_id)
        if suite and suite.case_ids:
            cases = (
                db.query(TestCase)
                .filter(TestCase.id.in_(suite.case_ids), TestCase.enabled.is_(True))
                .all()
            )
    elif scenario_id:
        scenario = db.get(BusinessScenario, scenario_id)
        if scenario:
            cases = []
    else:
        query = db.query(TestCase).filter(TestCase.enabled.is_(True), TestCase.is_deleted.is_(False))
        if project_id:
            query = query.filter(TestCase.project_id == project_id)
        cases = query.limit(500).all()

    # 场景模式：按步骤顺序执行，共享变量上下文
    if scenario_id:
        scenario = db.get(BusinessScenario, scenario_id)
        if scenario is None:
            raise ValueError("场景不存在")
        for step in scenario.steps:
            if step.is_deleted:
                continue
            config = dict(step.request_config or {})
            config["assertions"] = step.assert_config or []
            try:
                response, details, extracted = _execute_request(
                    db, config, environment_id, variables
                )
                status = "passed" if all(d.get("passed") for d in details) else "failed"
                variables.update(extracted)
                db.add(
                    ExecutionResult(
                        execution_id=execution.id, case_id=None,
                        case_no=f"SC{scenario_id}-STEP{step.order_no}",
                        case_name=step.name or f"场景步骤 {step.order_no}",
                        status=status,
                        duration_ms=int(response.get("duration_ms") or 0),
                        status_code=response.get("status_code"),
                        request_summary=f"{config.get('method', 'GET')} {build_url(config)}",
                        response_summary=(response.get("body") or "")[:2000],
                        assertion_details=details,
                        extracted_vars=extracted,
                    )
                )
                _log(db, execution.id, "INFO", f"场景步骤 {step.order_no} {status}", context=extracted)
            except Exception as exc:
                db.add(
                    ExecutionResult(
                        execution_id=execution.id, case_no=f"SC{scenario_id}-STEP{step.order_no}",
                        case_name=step.name or f"场景步骤 {step.order_no}",
                        status="error", error_message=str(exc)[:1000],
                    )
                )
                _log(db, execution.id, "ERROR", f"场景步骤 {step.order_no} 异常: {exc}")
        db.commit()
        return _finalize(db, execution)

    for case in cases:
        config = dict(case.request_config or {})
        config["assertions"] = case.assertions or []
        try:
            response, details, extracted = _execute_request(
                db, config, environment_id, variables
            )
            status = "passed" if all(d.get("passed") for d in details) else "failed"
            variables.update(extracted)
            db.add(
                ExecutionResult(
                    execution_id=execution.id,
                    case_id=case.id,
                    case_no=case.case_no,
                    case_name=case.name,
                    endpoint_id=case.endpoint_id,
                    status=status,
                    duration_ms=int(response.get("duration_ms") or 0),
                    status_code=response.get("status_code"),
                    request_summary=f"{case.method or config.get('method', 'GET')} {build_url(config)}",
                    response_summary=(response.get("body") or "")[:2000],
                    assertion_details=details,
                    extracted_vars=extracted,
                    error_message="" if status == "passed" else "; ".join(
                        str(d.get("message", "")) for d in details if not d.get("passed")
                    )[:1000],
                )
            )
            _log(db, execution.id, "INFO", f"{case.case_no} {status}", case_id=case.id)
        except ForbiddenError as exc:
            db.add(
                ExecutionResult(
                    execution_id=execution.id, case_id=case.id, case_no=case.case_no,
                    case_name=case.name, endpoint_id=case.endpoint_id, status="error",
                    error_message=f"SSRF 拦截: {exc}"[:1000],
                )
            )
            _log(db, execution.id, "ERROR", f"{case.case_no} 被 SSRF 拦截", case_id=case.id)
        except Exception as exc:
            db.add(
                ExecutionResult(
                    execution_id=execution.id, case_id=case.id, case_no=case.case_no,
                    case_name=case.name, endpoint_id=case.endpoint_id, status="error",
                    error_message=str(exc)[:1000],
                )
            )
            _log(db, execution.id, "ERROR", f"{case.case_no} 异常: {exc}", case_id=case.id)
        db.commit()  # 每条用例结束即持久化，进程中断也不丢结果
    return _finalize(db, execution)


def _finalize(db: Session, execution: TestExecution) -> TestExecution:
    results = (
        db.query(ExecutionResult)
        .filter(ExecutionResult.execution_id == execution.id, ExecutionResult.is_deleted.is_(False))
        .all()
    )
    passed, failed, errored, skipped, rate, p95 = _summarize(results)
    durations = [r.duration_ms for r in results if r.status in ("passed", "failed")]
    execution.total = len(results)
    execution.passed = passed
    execution.failed = failed
    execution.errored = errored
    execution.skipped = skipped
    execution.pass_rate = rate
    execution.p95_duration_ms = p95
    execution.avg_duration_ms = float(statistics.mean(durations)) if durations else 0.0
    execution.status = "passed" if failed == 0 and errored == 0 and results else "failed"
    execution.finished_at = utcnow()
    db.add(execution)
    db.commit()
    db.refresh(execution)
    return execution
