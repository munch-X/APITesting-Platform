"""测试环境：在导入应用之前注入测试配置，避免污染开发数据库。"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

TEST_DIR = tempfile.mkdtemp(prefix="mitm_platform_tests_")
# 默认 SQLite；设置 TEST_DATABASE_URL 可让同一套测试直接跑在 PostgreSQL 上
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{os.path.join(TEST_DIR, 'platform.db')}"
os.environ["ALLOWED_TARGET_HOSTS"] = "127.0.0.1"
os.environ["CAPTURE_API_TOKEN"] = "test-capture-token"
os.environ["DEFAULT_ADMIN_USERNAME"] = "admin"
os.environ["DEFAULT_ADMIN_PASSWORD"] = "admin123456"
os.environ["AI_ENABLED"] = "false"
# 测试只看纯后端行为：显式指向不存在的目录，避免本机已构建的 frontend/dist 改变 "/" 响应
os.environ["FRONTEND_DIST"] = os.path.join(TEST_DIR, "no-frontend-dist")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


class _MockHandler(BaseHTTPRequestHandler):
    def _reply(self) -> None:
        body = json.dumps(
            {"code": 0, "data": {"id": 1, "name": "ok"}, "message": "success"}
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = _reply
    do_POST = _reply
    do_PUT = _reply
    do_DELETE = _reply

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture(scope="session")
def mock_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _MockHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def auth_headers(client):
    response = client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "admin123456"}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["data"]["access_token"]}


@pytest.fixture
def project(client, auth_headers):
    code = "T" + uuid.uuid4().hex[:8].upper()
    response = client.post(
        "/api/v1/projects",
        json={"code": code, "name": "测试项目", "owner": "pytest"},
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def make_flow(host: str, method: str = "POST", path: str = "/v1/items/1") -> dict:
    return {
        "flow_id": uuid.uuid4().hex,
        "capture_id": "test-capture",
        "method": method,
        "url": f"http://{host}{path}?page=1",
        "host": host,
        "path": path,
        "path_template": "/v1/items/{id}",
        "dynamic_segments": [{"segment": "1", "kind": "id", "index": "2"}],
        "query_string": "page=1",
        "query": {"page": "1"},
        "protocol": "http",
        "content_type": "application/json",
        "request_headers": {"Content-Type": "application/json", "Authorization": "Bearer SECRET"},
        "request_body": '{"name":"tester","password":"p@ss"}',
        "request_params": [
            {"name": "page", "location": "query", "data_type": "string", "sample_value": "1"},
            {"name": "name", "location": "body", "data_type": "string", "sample_value": "tester"},
            {"name": "password", "location": "body", "data_type": "string", "sample_value": "***REDACTED***"},
        ],
        "request_structure": {"type": "object", "properties": {"name": {"type": "string"}}},
        "response_status": 200,
        "response_headers": {"Content-Type": "application/json"},
        "response_body": '{"code":0,"data":{"id":1}}',
        "response_structure": {"type": "object", "properties": {"code": {"type": "integer"}}},
        "duration_ms": 12,
        "started_at": "2026-12-16T14:00:00Z",
        "finished_at": "2026-12-16T14:00:00.012Z",
        "redacted_fields": ["$.headers.Authorization"],
    }
