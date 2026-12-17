"""数据库测试：表结构、约束、软删除、Alembic 基线。"""
from __future__ import annotations

from sqlalchemy import text

from app.db.base import Base, SessionLocal, engine
from app.db import models  # noqa: F401
from app.core.security import hash_password, verify_password

EXPECTED_TABLES = {
    "projects", "environments", "applications", "capture_sessions", "http_flows",
    "api_endpoints", "api_parameters", "api_schemas", "business_scenarios",
    "scenario_steps", "test_cases", "test_executions", "execution_results",
    "execution_logs", "audit_logs", "users", "test_suites", "variables",
    "flow_attachments",
}


def test_all_tables_created():
    names = set(Base.metadata.tables)
    assert EXPECTED_TABLES <= names, EXPECTED_TABLES - names
    if engine.dialect.name == "sqlite":
        sql = "SELECT name FROM sqlite_master WHERE type='table'"
    else:
        sql = "SELECT tablename FROM pg_tables WHERE schemaname='public'"
    with engine.connect() as conn:
        actual = {row[0] for row in conn.execute(text(sql))}
    assert EXPECTED_TABLES <= actual


def test_password_hash_and_verify():
    hashed = hash_password("S3cure!Pass")
    assert hashed.startswith("pbkdf2_sha256$")
    assert "S3cure!Pass" not in hashed
    assert verify_password("S3cure!Pass", hashed) is True
    assert verify_password("wrong", hashed) is False


def test_soft_delete_project(project, client, auth_headers):
    pid = project["id"]
    assert client.delete(f"/api/v1/projects/{pid}", headers=auth_headers).status_code == 200
    response = client.get(f"/api/v1/projects/{pid}", headers=auth_headers)
    assert response.status_code == 404
    db = SessionLocal()
    from app.db.models import Project

    row = db.get(Project, pid)
    assert row is not None and row.is_deleted is True
    db.close()
