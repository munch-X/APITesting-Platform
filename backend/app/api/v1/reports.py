"""测试报告：统计、趋势、失败详情、HTML/Excel 导出。"""
from __future__ import annotations

import io
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import pagination
from app.config import settings
from app.core.errors import NotFoundError
from app.core.response import ok, page
from app.core.safe import excel_safe, html_text, safe_filename
from app.core.security import get_current_user
from app.db.base import get_db, utcnow
from app.db.models import (
    ApiEndpoint, CaptureSession, ExecutionResult, HttpFlow,
    Project, TestCase, TestExecution, User,
)

router = APIRouter(prefix="/reports", tags=["测试报告"])


def _brief(e: TestExecution) -> dict[str, Any]:
    return {
        "id": e.id, "execution_no": e.execution_no, "status": e.status,
        "total": e.total, "passed": e.passed, "failed": e.failed,
        "skipped": e.skipped, "errored": e.errored, "pass_rate": e.pass_rate,
        "avg_duration_ms": e.avg_duration_ms, "p95_duration_ms": e.p95_duration_ms,
        "started_at": e.started_at, "finished_at": e.finished_at,
    }


@router.get("/summary")
def summary(
    project_id: int | None = None, db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    def scoped(model):
        q = db.query(func.count()).select_from(model)
        if project_id and hasattr(model, "project_id"):
            q = q.filter(model.project_id == project_id)
        return int(q.scalar() or 0)

    exec_query = db.query(TestExecution).filter(TestExecution.is_deleted.is_(False))
    if project_id:
        exec_query = exec_query.filter(TestExecution.project_id == project_id)
    executions = exec_query.count()
    avg_rate = exec_query.with_entities(func.avg(TestExecution.pass_rate)).scalar() or 0

    case_query = db.query(func.count()).select_from(TestCase).filter(TestCase.is_deleted.is_(False))
    if project_id:
        case_query = case_query.filter(TestCase.project_id == project_id)
    case_total = int(case_query.scalar() or 0)

    endpoint_query = db.query(func.count()).select_from(ApiEndpoint).filter(ApiEndpoint.is_deleted.is_(False))
    if project_id:
        endpoint_query = endpoint_query.filter(ApiEndpoint.project_id == project_id)
    endpoint_total = int(endpoint_query.scalar() or 0)
    covered = int(
        db.query(func.count(func.distinct(TestCase.endpoint_id)))
        .filter(TestCase.is_deleted.is_(False), TestCase.endpoint_id.isnot(None))
        .scalar() or 0
    )
    return ok(
        {
            "projects": scoped(Project),
            "capture_sessions": scoped(CaptureSession),
            "flows": scoped(HttpFlow),
            "endpoints": endpoint_total,
            "cases": case_total,
            "executions": executions,
            "avg_pass_rate": round(float(avg_rate), 2),
            "endpoint_coverage": round(covered / endpoint_total * 100, 2) if endpoint_total else 0,
        }
    )


@router.get("/trend")
def trend(
    days: int = Query(30, ge=1, le=365), project_id: int | None = None,
    db: Session = Depends(get_db), _: User = Depends(get_current_user),
):
    query = db.query(TestExecution).filter(
        TestExecution.is_deleted.is_(False),
        TestExecution.created_at >= utcnow() - timedelta(days=days),
    )
    if project_id:
        query = query.filter(TestExecution.project_id == project_id)
    rows = query.order_by(TestExecution.created_at).limit(200).all()
    return ok(
        [
            {
                "id": r.id, "execution_no": r.execution_no, "pass_rate": r.pass_rate,
                "total": r.total, "failed": r.failed, "created_at": r.created_at,
            }
            for r in rows
        ]
    )


@router.get("/failures")
def failures(
    limit: int = Query(10, ge=1, le=100), db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    rows = (
        db.query(ExecutionResult.endpoint_id, func.count().label("fail_count"))
        .filter(
            ExecutionResult.status.in_(["failed", "error"]),
            ExecutionResult.is_deleted.is_(False),
        )
        .group_by(ExecutionResult.endpoint_id)
        .order_by(func.count().desc())
        .limit(limit)
        .all()
    )
    data = []
    for endpoint_id, count in rows:
        name = ""
        if endpoint_id:
            ep = db.get(ApiEndpoint, endpoint_id)
            name = f"{ep.method} {ep.path_template}" if ep else ""
        data.append({"endpoint_id": endpoint_id, "endpoint": name, "fail_count": int(count)})
    return ok(data)


@router.get("/executions")
def list_reports(
    paging: dict = Depends(pagination), project_id: int | None = None,
    status: str | None = None, db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    query = db.query(TestExecution).filter(TestExecution.is_deleted.is_(False))
    if project_id:
        query = query.filter(TestExecution.project_id == project_id)
    if status:
        query = query.filter(TestExecution.status == status)
    total = query.count()
    rows = (
        query.order_by(TestExecution.created_at.desc())
        .offset((paging["page"] - 1) * paging["page_size"])
        .limit(paging["page_size"])
        .all()
    )
    return page([_brief(r) for r in rows], total, paging["page"], paging["page_size"])


def _results_of(db: Session, execution_id: int) -> list[ExecutionResult]:
    return (
        db.query(ExecutionResult)
        .filter(ExecutionResult.execution_id == execution_id, ExecutionResult.is_deleted.is_(False))
        .order_by(ExecutionResult.id)
        .all()
    )


@router.get("/executions/{execution_id}")
def execution_report(
    execution_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)
):
    execution = db.get(TestExecution, execution_id)
    if execution is None or execution.is_deleted:
        raise NotFoundError("执行记录不存在")
    data = _brief(execution)
    data["results"] = [
        {
            "id": r.id, "case_no": r.case_no, "case_name": r.case_name,
            "status": r.status, "duration_ms": r.duration_ms,
            "status_code": r.status_code, "request_summary": r.request_summary,
            "response_summary": (r.response_summary or "")[:1000],
            "assertion_details": r.assertion_details, "error_message": r.error_message,
            "extracted_vars": r.extracted_vars,
        }
        for r in _results_of(db, execution_id)
    ]
    return ok(data)


@router.get("/executions/{execution_id}/export")
def export_report(
    execution_id: int, format: str = Query("html", pattern="^(html|excel)$"),
    db: Session = Depends(get_db), _: User = Depends(get_current_user),
):
    execution = db.get(TestExecution, execution_id)
    if execution is None or execution.is_deleted:
        raise NotFoundError("执行记录不存在")
    results = _results_of(db, execution_id)
    if format == "excel":
        content = _excel_bytes(execution, results)
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        suffix = "xlsx"
    else:
        content = _html_bytes(execution, results)
        media = "text/html; charset=utf-8"
        suffix = "html"
    # 文件名来自数据库字段，必须清洗后再写入响应头，防止 CRLF/引号造成头注入
    filename = safe_filename(f"report_{execution.execution_no}.{suffix}", fallback=f"report.{suffix}")
    return Response(
        content=content,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
            # 导出的 HTML 中不含脚本；即便被本地打开也禁止加载/执行任何外部资源
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
        },
    )


def _fmt_dt(value: Any) -> str:
    """导出报告的时间统一为年月日时分秒。"""
    if value is None or value == "":
        return "-"
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value).replace("T", " ")[:19]


def _esc(value: Any) -> str:
    return html_text(value)


def _html_bytes(execution: TestExecution, results: list[ExecutionResult]) -> bytes:
    rows: list[str] = []
    for r in results:
        color = {"passed": "#137333", "failed": "#c5221f", "error": "#b06000"}.get(
            r.status, "#5f6368"
        )
        failures = "".join(
            f"<li>{_esc(str(d.get('type', '')))}: {_esc(str(d.get('message', '')))} "
            f"实际={_esc(str(d.get('actual', ''))[:120])}</li>"
            for d in (r.assertion_details or []) if not d.get("passed")
        )
        rows.append(
            "<tr>"
            f"<td>{_esc(r.case_no)}</td>"
            f"<td>{_esc(r.case_name)}</td>"
            f"<td style='color:{color};font-weight:600'>{_esc(r.status)}</td>"
            f"<td>{_esc(r.duration_ms)} ms</td><td>{_esc(r.status_code or '-')}</td>"
            f"<td>{_esc((r.error_message or '')[:200])}</td>"
            f"<td><ul>{failures}</ul></td>"
            "</tr>"
        )
    doc = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>测试报告 {_esc(execution.execution_no)}</title>
<style>
body{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC",sans-serif;margin:32px;color:#202124}}
h1{{font-size:22px}} .meta{{color:#5f6368;margin-bottom:20px}}
.cards{{display:flex;gap:12px;margin-bottom:24px}}
.card{{background:#f8f9fa;border:1px solid #e8eaed;border-radius:8px;padding:14px 20px;min-width:120px}}
.card b{{display:block;font-size:24px;margin-top:4px}}
table{{border-collapse:collapse;width:100%;font-size:13px}}
th,td{{border:1px solid #e8eaed;padding:8px;text-align:left;vertical-align:top}}
th{{background:#f8f9fa}}
</style></head><body>
<h1>{_esc(settings.APP_NAME)} · 测试报告</h1>
<div class="meta">执行编号：{_esc(execution.execution_no)} ｜ 状态：{_esc(execution.status)}
 ｜ 开始：{_esc(_fmt_dt(execution.started_at))} ｜ 结束：{_esc(_fmt_dt(execution.finished_at))}</div>
<div class="cards">
<div class="card">总数<b>{_esc(execution.total)}</b></div>
<div class="card">通过<b>{_esc(execution.passed)}</b></div>
<div class="card">失败<b>{_esc(execution.failed)}</b></div>
<div class="card">通过率<b>{_esc(execution.pass_rate)}%</b></div>
<div class="card">平均耗时<b>{_esc(f'{execution.avg_duration_ms:.1f}')} ms</b></div>
<div class="card">P95<b>{_esc(f'{execution.p95_duration_ms:.1f}')} ms</b></div>
</div>
<table><thead><tr><th>用例编号</th><th>用例名称</th><th>状态</th><th>耗时</th>
<th>状态码</th><th>错误信息</th><th>失败断言</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
</body></html>"""
    return doc.encode("utf-8")


def _excel_bytes(execution: TestExecution, results: list[ExecutionResult]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "执行摘要"
    ws.append(["字段", "值"])
    for key, value in (
        ("执行编号", execution.execution_no), ("状态", execution.status),
        ("总数", execution.total), ("通过", execution.passed),
        ("失败", execution.failed), ("跳过", execution.skipped),
        ("错误", execution.errored), ("通过率(%)", execution.pass_rate),
        ("平均响应(ms)", execution.avg_duration_ms), ("P95(ms)", execution.p95_duration_ms),
        ("开始时间", _fmt_dt(execution.started_at)), ("结束时间", _fmt_dt(execution.finished_at)),
    ):
        ws.append([key, excel_safe(value)])
    ws["A1"].font = Font(bold=True)
    ws["B1"].font = Font(bold=True)
    ws.column_dimensions["A"].width = 20
    ws.column_dimensions["B"].width = 40

    detail = wb.create_sheet("用例明细")
    headers = ["用例编号", "用例名称", "状态", "状态码", "耗时(ms)", "请求", "响应摘要", "错误信息"]
    detail.append(headers)
    header_fill = PatternFill("solid", fgColor="D9EAD3")
    for cell in detail[1]:
        cell.font = Font(bold=True)
        cell.fill = header_fill
        cell.alignment = Alignment(vertical="center")
    for r in results:
        # request_summary / response_summary / error_message 来自被测响应，
        # 可能以 = + - @ 开头，必须中和公式后再写入单元格
        detail.append([
            excel_safe(r.case_no), excel_safe(r.case_name), excel_safe(r.status),
            r.status_code, r.duration_ms,
            excel_safe(r.request_summary), excel_safe((r.response_summary or "")[:1000]),
            excel_safe(r.error_message),
        ])
    for column, width in zip("ABCDEFGH", (22, 40, 12, 10, 12, 60, 60, 40)):
        detail.column_dimensions[column].width = width
    stream = io.BytesIO()
    wb.save(stream)
    return stream.getvalue()
