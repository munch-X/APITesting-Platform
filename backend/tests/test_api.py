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


def test_design_method_catalog(client, auth_headers):
    """用例生成依据的业界通用测试设计方法论目录应完整可查。"""
    assert client.get("/api/v1/cases/design-methods").status_code == 401
    data = client.get("/api/v1/cases/design-methods", headers=auth_headers).json()["data"]
    keys = {m["key"] for m in data["methods"]}
    assert {
        "equivalence_partitioning", "boundary_value", "decision_table",
        "state_transition", "scenario", "idempotency", "contract",
        "robustness", "security", "performance",
    } <= keys
    templates = {t["case_type"] for t in data["templates"]}
    assert {"normal", "missing_required", "boundary_min", "boundary_max",
            "idempotency", "contract_schema", "decision_combo", "state_conflict"} <= templates
    # 追加的一批边界值 / 等价类细分取点
    assert {"eq_valid_boolean_false", "eq_valid_optional_omitted", "eq_invalid_format",
            "eq_invalid_negative", "eq_invalid_zero", "eq_invalid_whitespace",
            "eq_invalid_empty_collection", "boundary_min_minus", "boundary_min_plus",
            "boundary_max_minus", "boundary_max_plus", "boundary_length_max",
            "boundary_length_over", "boundary_collection_single", "boundary_pagination",
            "boundary_unicode"} <= templates
    eq_count = sum(1 for t in data["templates"] if t["method"] == "equivalence_partitioning")
    bva_count = sum(1 for t in data["templates"] if t["method"] == "boundary_value")
    assert eq_count >= 10 and bva_count >= 12
    assert all(t["method"] in keys for t in data["templates"])
    assert all(m.get("name") and m.get("description") for m in data["methods"])
    by_key = {m["key"]: m for m in data["methods"]}
    assert by_key["equivalence_partitioning"].get("typical_points")
    assert by_key["boundary_value"].get("typical_points")


def test_client_profiles_catalog(client, auth_headers):
    """多端画像应覆盖移动端与小程序端，并给出分端接入步骤。"""
    assert client.get("/api/v1/applications/client-profiles").status_code == 401
    data = client.get("/api/v1/applications/client-profiles", headers=auth_headers).json()["data"]
    keys = {p["key"] for p in data["profiles"]}
    assert {"web", "h5", "android", "ios", "miniapp", "other"} <= keys
    mini = next(p for p in data["profiles"] if p["key"] == "miniapp")
    assert "X-WX-Client" in mini["default_headers"]
    assert mini["default_headers"]["X-Client-Type"] == "miniapp"
    setup = client.get(
        "/api/v1/applications/client-profiles/miniapp/setup",
        params={"proxy": "http://127.0.0.1:8888"}, headers=auth_headers,
    ).json()["data"]
    assert setup["client_type"] == "miniapp"
    assert len(setup["steps"]) >= 4 and setup["cert_setup"] and setup["notes"]


def test_debug_client_type_injects_headers(client, auth_headers):
    """调试指定端型时应注入该端默认请求头，且显式请求头优先。"""
    from app.services.client_profiles import merge_headers

    assert merge_headers({}, "android")["X-Client-Type"] == "android"
    assert merge_headers({"X-Client-Type": "custom"}, "android")["X-Client-Type"] == "custom"
    assert merge_headers({}, "not-a-client") == {}
    response = client.post(
        "/api/v1/debug/send",
        json={"method": "GET", "url": "http://127.0.0.1:9/x", "client_type": "miniapp"},
        headers=auth_headers,
    )
    assert response.status_code == 200
    sent = response.json()["data"]["request"]["headers"]
    assert sent["X-Client-Type"] == "miniapp"
    assert "MicroMessenger" in sent["User-Agent"]


def test_generate_extended_boundary_equivalence_cases(client, auth_headers, project, mock_server):
    """新增的一批边界值/等价类模板应生成可用候选，并带上取点复核元数据。"""
    import json

    host = mock_server.replace("http://", "")
    session = client.post(
        "/api/v1/capture/sessions",
        json={"name": "边界取点录制", "project_id": project["id"], "proxy_port": 18890},
        headers=auth_headers,
    ).json()["data"]
    flow = make_flow(host)
    flow["url"] = f"http://{host}/v1/items/1?page=1&size=20"
    flow["query_string"] = "page=1&size=20"
    flow["query"] = {"page": "1", "size": "20"}
    flow["request_body"] = json.dumps(
        {"email": "a@example.com", "count": 3, "enabled": True, "tags": ["x"]}
    )
    flow["request_params"] = [
        {"name": "page", "location": "query", "data_type": "string", "sample_value": "1"},
        {"name": "size", "location": "query", "data_type": "integer", "sample_value": "20"},
        {"name": "email", "location": "body", "data_type": "string", "sample_value": "a@example.com"},
        {"name": "count", "location": "body", "data_type": "integer", "sample_value": "3"},
        {"name": "enabled", "location": "body", "data_type": "boolean", "sample_value": "true"},
        {"name": "tags", "location": "body", "data_type": "array", "sample_value": "[]"},
    ]
    ingested = client.post(
        "/api/v1/capture/flows/batch",
        json={"capture_id": session["capture_id"], "flows": [flow]},
        headers={"X-Capture-Token": "test-capture-token"},
    )
    assert ingested.json()["data"]["inserted"] == 1
    endpoints = client.get(
        "/api/v1/endpoints", params={"project_id": project["id"]}, headers=auth_headers
    ).json()["data"]["items"]
    ep = next(e for e in endpoints if e["path_template"] == "/v1/items/{id}")

    resp = client.post(f"/api/v1/cases/generate?endpoint_id={ep['id']}", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    cases = resp.json()["data"]["cases"]
    types = {c["case_type"] for c in cases}
    assert {"boundary_min_minus", "boundary_max_plus", "boundary_length_over",
            "boundary_pagination", "eq_invalid_format", "eq_valid_boolean_false",
            "eq_valid_optional_omitted", "eq_invalid_empty_collection"} <= types

    by_type = {c["case_type"]: c for c in cases}
    design = by_type["boundary_max_plus"]["request_config"]["_design"]
    assert design["boundary_point"] == "max_plus"
    assert design["method"] == "boundary_value" and design.get("target_param")
    assert by_type["eq_invalid_format"]["request_config"]["_design"]["equivalence_class"].startswith("无效")
    over_cfg = by_type["boundary_length_over"]["request_config"]
    over_values = list((over_cfg.get("body") or {}).values()) + list((over_cfg.get("query") or {}).values())
    assert any(isinstance(v, str) and len(v) == 256 for v in over_values)
    assert by_type["boundary_pagination"]["request_config"]["query"]["page"] == "0"
    assert by_type["boundary_pagination"]["request_config"]["query"]["size"] == "101"
    assert all(c["expected_confirmed"] is False for c in cases)
    assert all(c["request_config"]["_design"].get("rationale") for c in cases)

    # 扩展模板追加在末尾：编号不重号、且都排在原 20 类之后；重复生成不产生新用例
    nums = [int(c["case_no"].rsplit("-", 1)[1]) for c in cases]
    assert len(nums) == len(set(nums)) and max(nums) > 20
    assert all(int(c["case_no"].rsplit("-", 1)[1]) > 20 for c in cases
               if c["request_config"]["_design"].get("boundary_point")
               or c["request_config"]["_design"].get("equivalence_class"))
    again = client.post(f"/api/v1/cases/generate?endpoint_id={ep['id']}", headers=auth_headers)
    assert again.json()["data"]["created"] == 0
