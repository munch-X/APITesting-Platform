"""安全回归测试：SQL 注入 / XSS / 导出注入 / SSRF / 越权 / 弱配置。

本文件是「安全自查」的可执行验收：任何一项失败都意味着对应防护被回退。
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import Request
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.api.v1.reports import _excel_bytes, _html_bytes
from app.config import Settings, settings
from app.core.errors import (
    integrity_error_handler, sqlalchemy_error_handler, unhandled_error_handler,
)
from app.core.safe import escape_like, excel_safe, like_contains, safe_filename
from app.core.security import LoginRateLimiter, login_limiter
from app.core.ssrf import resolve_and_validate
from app.db.models import Project
from app.repositories.base import CRUDBase


def test_safe_helpers():
    assert escape_like("50%_off\\") == "50\\%\\_off\\\\"
    assert like_contains("a%b") == "%a\\%b%"
    assert safe_filename('report_1.html"\r\nX-Evil: 1') == "report_1.htmlX-Evil1"
    assert safe_filename("../../../etc/passwd") == "......etcpasswd"
    assert excel_safe('=cmd|"/c calc"') == "'" + '=cmd|"/c calc"'
    assert excel_safe("@SUM(1)") == "'@SUM(1)"
    assert excel_safe(12) == 12


def test_crud_column_whitelist():
    repo = CRUDBase(Project)
    assert repo._column("name") is not None
    assert repo._column("__class__") is None
    assert repo._column("__table__") is None
    assert repo._column("password_hash") is None


def test_sql_injection_payloads_are_inert(client, auth_headers):
    # 排序列名只允许普通标识符，且必须是模型真实列
    bad = client.get(
        "/api/v1/projects",
        params={"sort_by": "id; DROP TABLE projects;--"}, headers=auth_headers,
    )
    assert bad.status_code == 422
    # 关键字里的注入串只作为字面量参与参数化 LIKE，不破坏查询也不影响后续请求
    r = client.get(
        "/api/v1/projects",
        params={"keyword": "' OR 1=1 --", "sort_by": "password_hash"}, headers=auth_headers,
    )
    assert r.status_code == 200
    assert client.get("/api/v1/projects", headers=auth_headers).status_code == 200


def test_error_handlers_do_not_leak_sql():
    request = Request({"type": "http", "method": "GET", "path": "/", "headers": []})
    leak = "INSERT INTO users (username, password_hash) VALUES ('admin', 'secret')"
    for handler, exc in (
        (integrity_error_handler, IntegrityError("stmt", {}, Exception(leak))),
        (sqlalchemy_error_handler, SQLAlchemyError(leak)),
        (unhandled_error_handler, RuntimeError(leak)),
    ):
        response = asyncio.run(handler(request, exc))
        body = response.body.decode()
        assert leak not in body, handler.__name__
        assert "password_hash" not in body, handler.__name__
        assert response.status_code in (409, 500)


def test_ssrf_common_bypasses_blocked():
    with pytest.raises(Exception) as e:
        resolve_and_validate("http://user:pass@127.0.0.1:8080/admin")
    assert "用户名或密码" in str(e.value)
    with pytest.raises(Exception) as e:
        resolve_and_validate("http://169.254.169.254/latest/meta-data/")
    assert "元数据" in str(e.value)
    with pytest.raises(Exception):
        resolve_and_validate("file:///etc/passwd")
    # 白名单内的本地 mock 仍可用（管理员显式授权的目标环境）
    assert resolve_and_validate("http://127.0.0.1:9999/v1/items")[1] == "127.0.0.1"


def test_debug_send_requires_editor(client, auth_headers):
    created = client.post(
        "/api/v1/system/users",
        json={"username": "viewer_sec", "password": "viewer123", "role": "viewer"},
        headers=auth_headers,
    )
    assert created.status_code == 200, created.text
    token = client.post(
        "/api/v1/auth/login", json={"username": "viewer_sec", "password": "viewer123"}
    ).json()["data"]["access_token"]
    r = client.post(
        "/api/v1/debug/send",
        json={"method": "GET", "url": "http://127.0.0.1:9999/"},
        headers={"Authorization": "Bearer " + token},
    )
    assert r.status_code == 403
    assert "权限" in r.json()["message"]


def test_branding_rejects_real_credentials(client, auth_headers):
    r = client.put(
        "/api/v1/system/branding",
        json={"values": {"demo_account": "admin", "demo_password": "admin123456"}},
        headers=auth_headers,
    )
    assert r.status_code == 422
    r2 = client.put(
        "/api/v1/system/branding",
        json={"values": {"demo_account": "demo", "demo_password": "admin123456"}},
        headers=auth_headers,
    )
    assert r2.status_code == 422
    # 合法的演示凭据可保存，且公开接口不会带出任何系统密钥
    ok = client.put(
        "/api/v1/system/branding",
        json={"values": {"demo_account": "demo", "demo_password": "demo-only-123", "demo_text": "演示"}},
        headers=auth_headers,
    )
    assert ok.status_code == 200, ok.text
    public = client.get("/api/v1/system/branding").json()["data"]
    assert public["demo_password"] == "demo-only-123"
    assert "secret_key" not in str(public).lower()
    client.put(
        "/api/v1/system/branding",
        json={"values": {"demo_account": "", "demo_password": "", "demo_text": ""}},
        headers=auth_headers,
    )


def test_report_export_escaping_and_formula_neutralization():
    execution = SimpleNamespace(
        execution_no='EXE-1"<script>alert(1)</script>', status="failed",
        started_at=None, finished_at=None, total=1, passed=0, failed=1,
        skipped=0, errored=0, pass_rate=0, avg_duration_ms=1.0, p95_duration_ms=1.0,
    )
    result = SimpleNamespace(
        case_no="TC-1", case_name="=1+1<script>x</script>", status="failed",
        duration_ms=1, status_code=200, assertion_details=[
            {"type": "status_code", "message": "<img src=x onerror=alert(1)>", "passed": False, "actual": "<script>"}
        ],
        error_message="<svg onload=alert(1)>", request_summary="=HYPERLINK(\"http://evil\")",
        response_summary="@SUM(1+1)",
    )
    html = _html_bytes(execution, [result]).decode()
    assert "<script>" not in html
    assert "<img" not in html
    assert "<svg" not in html
    assert "&lt;script&gt;" in html and "&lt;img" in html

    from openpyxl import load_workbook
    import io
    wb = load_workbook(io.BytesIO(_excel_bytes(execution, [result])))
    detail = wb["用例明细"]
    assert detail["B2"].value.startswith("'")
    assert detail["F2"].value.startswith("'")
    assert detail["G2"].value.startswith("'")


def test_security_headers_present(client, auth_headers):
    r = client.get("/health")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["Referrer-Policy"] == "no-referrer"
    assert client.get("/api/v1/system/config", headers=auth_headers).headers["Cache-Control"] == "no-store"


def test_login_rate_limit():
    # 使用独立限流器验证逻辑，避免污染全局 admin 登录
    standalone = LoginRateLimiter(max_attempts=3, window=60, lock=60)
    standalone.check("k")
    standalone.record_failure("k")
    standalone.record_failure("k")
    standalone.check("k")
    standalone.record_failure("k")
    with pytest.raises(Exception) as e:
        standalone.check("k")
    assert e.value.http_status == 429
    standalone.reset("k")
    standalone.check("k")


def test_prod_rejects_weak_defaults():
    safe = Settings(_env_file=None, ENV="prod", SECRET_KEY="a" * 40,
                    DEFAULT_ADMIN_PASSWORD="b" * 20, CAPTURE_API_TOKEN="c" * 20)
    safe.validate_runtime_security()
    weak = Settings(_env_file=None, ENV="prod", SECRET_KEY="dev-only-secret-change-me",
                    DEFAULT_ADMIN_PASSWORD="admin123456", CAPTURE_API_TOKEN="change-me-capture-token")
    with pytest.raises(RuntimeError) as e:
        weak.validate_runtime_security()
    assert "SECRET_KEY" in str(e.value)
    assert settings.ENV  # 当前测试环境不受生产校验影响
