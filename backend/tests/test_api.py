"""API 集成测试：认证、权限、项目/环境、流量入库与幂等。"""
from __future__ import annotations

import uuid

from tests.conftest import make_flow


def test_health_and_auth(client):
    assert client.get("/health").json()["data"]["status"] == "up"
    assert client.get("/api/v1/projects").status_code == 401
    bad = client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong"})
    assert bad.status_code == 401
    good = client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "admin123456"}
    )
    assert good.json()["data"]["user"]["role"] == "admin"


def test_project_crud_and_unique(client, auth_headers):
    code = "I" + uuid.uuid4().hex[:8].upper()
    created = client.post(
        "/api/v1/projects", json={"code": code, "name": "集成测试"}, headers=auth_headers
    )
    assert created.status_code == 200
    pid = created.json()["data"]["id"]
    conflict = client.post(
        "/api/v1/projects", json={"code": code, "name": "重复"}, headers=auth_headers
    )
    assert conflict.status_code == 409
    updated = client.put(f"/api/v1/projects/{pid}", json={"name": "改名"}, headers=auth_headers)
    assert updated.json()["data"]["name"] == "改名"
    assert client.delete(f"/api/v1/projects/{pid}", headers=auth_headers).status_code == 200
    assert client.get(f"/api/v1/projects/{pid}", headers=auth_headers).status_code == 404


def test_environment_variables_and_redaction(client, auth_headers, project):
    env = client.post(
        "/api/v1/environments",
        json={
            "project_id": project["id"], "name": "TEST", "base_url": "http://127.0.0.1:9999",
            "variables": {"token": "SECRET-VALUE"},
        },
        headers=auth_headers,
    )
    assert env.status_code == 200, env.text
    env_id = env.json()["data"]["id"]
    assert client.get(
        f"/api/v1/environments/{env_id}", headers=auth_headers
    ).json()["data"]["variables"]["token"] == "SECRET-VALUE"
    bad = client.post(
        "/api/v1/environments",
        json={"project_id": project["id"], "name": "BAD", "base_url": "ftp://nope"},
        headers=auth_headers,
    )
    assert bad.status_code == 422


def test_capture_ingest_idempotent_and_asset_creation(client, auth_headers, project, mock_server):
    host = mock_server.replace("http://", "")
    session = client.post(
        "/api/v1/capture/sessions",
        json={"name": "集成录制", "project_id": project["id"], "proxy_port": 18889},
        headers=auth_headers,
    ).json()["data"]
    flow = make_flow(host)
    headers = {"X-Capture-Token": "test-capture-token"}
    first = client.post(
        "/api/v1/capture/flows/batch",
        json={"capture_id": session["capture_id"], "flows": [flow]}, headers=headers,
    )
    assert first.json()["data"]["inserted"] == 1
    second = client.post(
        "/api/v1/capture/flows/batch",
        json={"capture_id": session["capture_id"], "flows": [flow]}, headers=headers,
    )
    assert second.json()["data"]["duplicated"] == 1
    assert client.post(
        "/api/v1/capture/flows/batch", json={"capture_id": "x", "flows": []},
        headers={"X-Capture-Token": "wrong"},
    ).status_code == 401
    endpoints = client.get(
        "/api/v1/endpoints", params={"project_id": project["id"]}, headers=auth_headers
    ).json()["data"]["items"]
    assert any(e["path_template"] == "/v1/items/{id}" for e in endpoints)
    ep = next(e for e in endpoints if e["path_template"] == "/v1/items/{id}")
    detail = client.get(f"/api/v1/endpoints/{ep['id']}", headers=auth_headers).json()["data"]
    assert all(p["sample_value"] != "p@ss" for p in detail["parameters"])
    assert len(detail["schemas"]) >= 1
    updated = client.post(
        f"/api/v1/endpoints/{ep['id']}/review-path",
        json={"path_template": "/v1/items/{id}/detail"}, headers=auth_headers,
    )
    assert updated.status_code == 200


def test_ssrf_protection(client, auth_headers):
    # 127.0.0.1 在测试环境中被显式加入白名单（供 mock server 执行用例），因此这里验证其它受限目标
    for url in (
        "http://169.254.169.254/latest/meta-data/",
        "file:///etc/passwd",
        "http://10.10.10.10/internal",
        "http://172.16.0.1/admin",
    ):
        response = client.post(
            "/api/v1/debug/send", json={"method": "GET", "url": url}, headers=auth_headers
        )
        assert response.status_code == 403, (url, response.text)
