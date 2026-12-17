"""系统管理：界面配置、关于与运行配置的结构契约测试。"""
from __future__ import annotations


BRANDING_FIELDS = (
    "app_name", "brand_title", "brand_subtitle", "brand_logo_text",
    "login_title", "login_subtitle", "login_tip", "demo_text",
    "demo_account", "demo_password", "footer_text",
)


def test_branding_is_public_and_complete(client):
    # 登录页无 token 也要能读到界面文案
    response = client.get("/api/v1/system/branding")
    assert response.status_code == 200
    data = response.json()["data"]
    for field in BRANDING_FIELDS:
        assert field in data


def test_branding_default_has_no_tech_stack_subtitle(client):
    data = client.get("/api/v1/system/branding").json()["data"]
    subtitle = data["brand_subtitle"].lower()
    # 副标题只放产品定位，不暴露具体技术实现（mitmproxy / pytest 等）
    assert "mitmproxy" not in subtitle
    assert "pytest" not in subtitle


def test_branding_update_requires_admin(client):
    response = client.put("/api/v1/system/branding", json={"values": {"login_title": "x"}})
    assert response.status_code == 401


def test_branding_update_persists_and_restores(client, auth_headers):
    original = client.get("/api/v1/system/branding").json()["data"]
    try:
        response = client.put(
            "/api/v1/system/branding",
            json={"values": {"brand_title": "另一个产品的测试平台", "demo_text": "演示账号 demo"}},
            headers=auth_headers,
        )
        assert response.status_code == 200
        assert response.json()["data"]["brand_title"] == "另一个产品的测试平台"
        # 无需鉴权的公开读也要看到新值
        refreshed = client.get("/api/v1/system/branding").json()["data"]
        assert refreshed["demo_text"] == "演示账号 demo"
    finally:
        client.put("/api/v1/system/branding", json={"values": original}, headers=auth_headers)


def test_branding_rejects_unknown_field(client, auth_headers):
    response = client.put(
        "/api/v1/system/branding", json={"values": {"unknown": "x"}}, headers=auth_headers
    )
    assert response.status_code == 422
    assert "未知配置项" in response.json()["message"]


def test_about_contains_tech_stack(client, auth_headers):
    response = client.get("/api/v1/system/about", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["version"]
    assert len(data["stack"]) >= 5
    assert {item["layer"] for item in data["stack"]} >= {"后端框架", "前端"}


def test_config_exposes_pipeline_target(client, auth_headers):
    response = client.get("/api/v1/system/config", headers=auth_headers)
    assert response.status_code == 200
    target = response.json()["data"]["pipeline_target"]
    for key in ("name", "base_url", "login_path", "biz_path", "biz_headers", "token_path"):
        assert key in target
