"""一键链路 / 基于已录制接口的调试入口：结构契约测试（不依赖外网）。"""
from __future__ import annotations


def test_pipeline_overview_shape(client, auth_headers):
    response = client.get("/api/v1/pipelines/overview", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()["data"]
    assert "initialized" in data
    assert "chain_cases" in data and "chain_endpoints" in data


def test_recorded_endpoints_is_list(client, auth_headers):
    response = client.get("/api/v1/debug/endpoints", headers=auth_headers)
    assert response.status_code == 200
    assert isinstance(response.json()["data"], list)


def test_pipeline_run_requires_credentials(client, auth_headers):
    # 未配置 BZ_USER/BZ_PASSWORD 的测试进程必须给出明确原因，而不是静默失败
    response = client.post("/api/v1/pipelines/run", json={"mode": "full"}, headers=auth_headers)
    assert response.status_code in (400, 422)
    assert "凭据" in response.json()["message"]


def test_debug_send_rejects_unknown_body_type(client, auth_headers):
    response = client.post(
        "/api/v1/debug/send",
        json={"method": "GET", "url": "https://example.com/x", "body_type": "evil"},
        headers=auth_headers,
    )
    assert response.status_code == 422
