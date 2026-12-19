"""端到端验收：录制 → 资产 → 用例 → 执行 → 报告 → AI。"""
from __future__ import annotations

from tests.conftest import make_flow


def test_full_pipeline(client, auth_headers, project, mock_server):
    host = mock_server.replace("http://", "")
    session = client.post(
        "/api/v1/capture/sessions",
        json={"name": "E2E", "project_id": project["id"], "proxy_port": 18890},
        headers=auth_headers,
    ).json()["data"]
    flow = make_flow(host)
    ingest = client.post(
        "/api/v1/capture/flows/batch",
        json={"capture_id": session["capture_id"], "flows": [flow]},
        headers={"X-Capture-Token": "test-capture-token"},
    )
    assert ingest.json()["data"]["inserted"] == 1

    endpoint = next(
        e for e in client.get(
            "/api/v1/endpoints", params={"project_id": project["id"]}, headers=auth_headers
        ).json()["data"]["items"]
        if e["path_template"] == "/v1/items/{id}"
    )
    endpoint_id = endpoint["id"]

    gen = client.post(
        "/api/v1/cases/generate", params={"endpoint_id": endpoint_id}, headers=auth_headers
    )
    assert gen.json()["data"]["created"] >= 5
    cases = client.get(
        "/api/v1/cases", params={"endpoint_id": endpoint_id, "page_size": 100}, headers=auth_headers
    ).json()["data"]["items"]
    normal = next(c for c in cases if c["case_type"] == "normal")
    assert normal["expected_confirmed"] is False  # 预期不得自动判定正确

    env = client.post(
        "/api/v1/environments",
        json={"project_id": project["id"], "name": "E2E", "base_url": mock_server, "is_default": True},
        headers=auth_headers,
    ).json()["data"]

    run = client.post(
        "/api/v1/executions/run",
        json={
            "project_id": project["id"], "environment_id": env["id"],
            "case_ids": [normal["id"]], "trigger": "pytest",
        },
        headers=auth_headers,
    )
    assert run.status_code == 200, run.text
    execution = run.json()["data"]
    assert execution["status"] == "passed"
    assert execution["total"] == 1 and execution["passed"] == 1

    detail = client.get(f"/api/v1/executions/{execution['id']}", headers=auth_headers).json()["data"]
    assert detail["results"][0]["status"] == "passed"
    assert detail["results"][0]["assertion_details"][0]["passed"] is True
    assert client.get(
        f"/api/v1/executions/{execution['id']}/logs", headers=auth_headers
    ).json()["data"]["total"] >= 1

    report = client.get(
        f"/api/v1/reports/executions/{execution['id']}", headers=auth_headers
    )
    assert report.json()["data"]["passed"] == 1
    for fmt, magic in (("html", b"<!DOCTYPE html>"), ("excel", b"PK")):
        exported = client.get(
            f"/api/v1/reports/executions/{execution['id']}/export",
            params={"format": fmt}, headers=auth_headers,
        )
        assert exported.status_code == 200
        assert exported.content.startswith(magic)

    analysis = client.post(
        f"/api/v1/ai/analyze-endpoint/{endpoint_id}", headers=auth_headers
    ).json()["data"]
    assert analysis["requires_review"] is True and analysis["category"]
    candidates = client.post(
        f"/api/v1/cases/generate", params={"endpoint_id": endpoint_id}, headers=auth_headers
    )
    assert candidates.status_code == 200
    summary = client.post(
        f"/api/v1/ai/execution-summary/{execution['id']}", headers=auth_headers
    ).json()["data"]
    assert "通过" in summary["summary"]
