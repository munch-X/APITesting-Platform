"""阶段一验收测试：健康检查、认证、项目/环境/变量/应用端完整 CRUD、统一异常与配置。

覆盖阶段一要求的全部 API（不含后续阶段模块）。
"""
from __future__ import annotations

import uuid

from app.config import settings
from app.core.logging import redact as redact_log_value
from app.db.base import engine


def _uid(prefix: str = "P") -> str:
    return prefix + uuid.uuid4().hex[:10].upper()


def _assert_envelope(body: dict, code: int = 0) -> None:
    """统一响应 / 统一异常：结构必须一致。"""
    assert body["code"] == code, body
    assert set(body) >= {"code", "message", "data", "detail"}, body
    assert isinstance(body["message"], str) and body["message"]


# ─── 10. 健康检查接口 ────────────────────────────────────────────
def test_health_check_and_root(client):
    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    _assert_envelope(body)
    assert body["data"]["status"] == "up"
    assert body["data"]["version"] == "1.0.0"
    assert body["data"]["env"] == settings.ENV

    root = client.get("/")
    _assert_envelope(root.json())
    assert root.json()["data"]["docs"] == "/docs"


# ─── 7/8/9. 统一异常、统一日志、配置管理 ─────────────────────────
def test_unified_error_envelope(client, auth_headers):
    # 404 业务异常
    missing = client.get("/api/v1/projects/99999999", headers=auth_headers)
    assert missing.status_code == 404
    _assert_envelope(missing.json(), 404)
    assert missing.json()["data"] is None
    # 422 参数校验异常（detail 为结构化错误列表）
    invalid = client.post(
        "/api/v1/projects", json={"code": "非法编码!", "name": "x"}, headers=auth_headers
    )
    assert invalid.status_code == 422
    _assert_envelope(invalid.json(), 422)
    assert isinstance(invalid.json()["detail"], list)
    # 401 认证异常
    unauth = client.get("/api/v1/projects")
    assert unauth.status_code == 401
    _assert_envelope(unauth.json(), 401)
    # 无效 token
    bad_token = client.get(
        "/api/v1/projects", headers={"Authorization": "Bearer not-a-real-token"}
    )
    assert bad_token.status_code == 401
    _assert_envelope(bad_token.json(), 401)


def test_logging_redaction_and_settings():
    # 统一日志：敏感键递归脱敏
    assert redact_log_value({"password": "p@ss", "nested": {"access_token": "t"}}) == {
        "password": "***", "nested": {"access_token": "***"}
    }
    assert redact_log_value([{"Authorization": "Bearer x"}, {"name": "ok"}]) == [
        {"Authorization": "***"}, {"name": "ok"}
    ]
    # 配置管理：全部来自 Settings，连接池参数可读
    assert settings.APP_NAME
    assert settings.JWT_ALGORITHM == "HS256"
    assert settings.DB_POOL_SIZE >= 1
    assert settings.DB_MAX_OVERFLOW >= 0
    assert settings.DB_POOL_RECYCLE > 0
    assert settings.DB_CONNECT_TIMEOUT > 0
    assert settings.is_sqlite or settings.is_postgres
    # SQLAlchemy 2.x 引擎已创建（SQLite 测试环境使用 StaticPool/默认池）
    assert engine is not None


# ─── 13. 项目管理 CRUD ──────────────────────────────────────────
def test_project_crud_full(client, auth_headers):
    code = _uid()
    payload = {"code": code, "name": "阶段一项目", "description": "验收用", "owner": "qa", "status": "active"}
    created = client.post("/api/v1/projects", json=payload, headers=auth_headers)
    assert created.status_code == 200, created.text
    _assert_envelope(created.json())
    pid = created.json()["data"]["id"]
    assert created.json()["data"]["code"] == code

    # 详情
    detail = client.get(f"/api/v1/projects/{pid}", headers=auth_headers)
    assert detail.status_code == 200
    assert detail.json()["data"]["owner"] == "qa"
    assert detail.json()["data"]["created_at"]

    # 列表：keyword / status / 分页 / 排序
    listed = client.get(
        "/api/v1/projects", params={"keyword": code, "status": "active", "page": 1, "page_size": 10, "sort_by": "id", "order": "desc"},
        headers=auth_headers,
    )
    _assert_envelope(listed.json())
    data = listed.json()["data"]
    assert data["total"] == 1 and data["page"] == 1 and data["page_size"] == 10
    assert data["items"][0]["id"] == pid
    assert data["total_pages"] == 1

    # 编辑
    updated = client.put(
        f"/api/v1/projects/{pid}",
        json={"name": "阶段一项目-改名", "description": "已更新", "status": "archived"},
        headers=auth_headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["name"] == "阶段一项目-改名"
    assert updated.json()["data"]["status"] == "archived"
    assert updated.json()["data"]["code"] == code  # 编码不可改

    # 唯一约束冲突
    conflict = client.post("/api/v1/projects", json={"code": code, "name": "重复编码"}, headers=auth_headers)
    assert conflict.status_code == 409
    _assert_envelope(conflict.json(), 409)

    # 删除（软删除）后不可查
    deleted = client.delete(f"/api/v1/projects/{pid}", headers=auth_headers)
    assert deleted.status_code == 200
    assert deleted.json()["message"] == "项目已删除"
    assert client.get(f"/api/v1/projects/{pid}", headers=auth_headers).status_code == 404
    assert client.delete(f"/api/v1/projects/{pid}", headers=auth_headers).status_code == 404


# ─── 14. 环境管理 CRUD ──────────────────────────────────────────
def test_environment_crud_full(client, auth_headers, project):
    pid = project["id"]
    url = "/api/v1/environments"
    created = client.post(
        url,
        json={"project_id": pid, "name": "测试环境", "base_url": "https://test.example.com",
              "description": "验收", "is_default": True, "variables": {"token": "abc", "timeout": 30}},
        headers=auth_headers,
    )
    assert created.status_code == 200, created.text
    env = created.json()["data"]
    env_id = env["id"]
    assert env["is_default"] is True
    assert env["variables"] == {"token": "abc", "timeout": 30}

    # 项目不存在 / 同名冲突 / 非法 base_url
    assert client.post(url, json={"project_id": 99999999, "name": "x"}, headers=auth_headers).status_code == 404
    assert client.post(url, json={"project_id": pid, "name": "测试环境"}, headers=auth_headers).status_code == 409
    assert client.post(url, json={"project_id": pid, "name": "BAD", "base_url": "ftp://nope"}, headers=auth_headers).status_code == 422

    # 详情 + 列表筛选
    assert client.get(f"{url}/{env_id}", headers=auth_headers).json()["data"]["base_url"] == "https://test.example.com"
    listed = client.get(url, params={"project_id": pid, "keyword": "测试环境", "page": 1, "page_size": 10}, headers=auth_headers)
    assert listed.json()["data"]["total"] >= 1
    assert any(e["id"] == env_id for e in listed.json()["data"]["items"])

    # 编辑（含变量替换）
    updated = client.put(
        f"{url}/{env_id}", json={"name": "预发环境", "base_url": "https://staging.example.com", "variables": {"token": "new"}},
        headers=auth_headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["name"] == "预发环境"
    assert updated.json()["data"]["variables"] == {"token": "new"}

    # 默认环境互斥
    second = client.post(url, json={"project_id": pid, "name": "正式环境", "is_default": True}, headers=auth_headers)
    assert second.status_code == 200
    assert client.get(f"{url}/{env_id}", headers=auth_headers).json()["data"]["is_default"] is False

    # 删除
    assert client.delete(f"{url}/{env_id}", headers=auth_headers).status_code == 200
    assert client.get(f"{url}/{env_id}", headers=auth_headers).status_code == 404
    assert client.delete(f"{url}/{second.json()['data']['id']}", headers=auth_headers).status_code == 200


def test_environment_variables_crud(client, auth_headers):
    url = "/api/v1/environments/variables"
    name = "var_" + uuid.uuid4().hex[:8]
    created = client.post(
        url, json={"scope": "global", "ref_id": 0, "name": name, "value": "v1", "description": "验收"},
        headers=auth_headers,
    )
    assert created.status_code == 200, created.text
    var_id = created.json()["data"]["id"]
    assert created.json()["data"]["value"] == "v1"

    # upsert 更新
    upserted = client.post(url, json={"scope": "global", "ref_id": 0, "name": name, "value": "v2"}, headers=auth_headers)
    assert upserted.json()["data"]["id"] == var_id
    assert upserted.json()["data"]["value"] == "v2"

    # 敏感变量在列表中脱敏
    secret = client.post(
        url, json={"scope": "global", "ref_id": 0, "name": name + "_S", "value": "SECRET", "is_secret": True},
        headers=auth_headers,
    )
    assert secret.status_code == 200
    listed = client.get(url + "/list", params={"scope": "global"}, headers=auth_headers)
    assert listed.status_code == 200
    values = {v["name"]: v["value"] for v in listed.json()["data"]}
    assert values[name] == "v2"
    assert values[name + "_S"] == "******"

    # 软删除
    assert client.delete(f"{url}/{var_id}", headers=auth_headers).status_code == 200
    assert client.delete(f"{url}/{var_id}", headers=auth_headers).status_code == 200
    assert name not in {v["name"] for v in client.get(url + "/list", headers=auth_headers).json()["data"]}


# ─── 15. 应用端管理 CRUD（Web / Android / iOS / 小程序 / H5） ─────
def test_application_crud_full(client, auth_headers, project):
    pid = project["id"]
    url = "/api/v1/applications"
    types = [
        ("web", "Web端"), ("android", "安卓端"), ("ios", "iOS端"),
        ("miniapp", "微信小程序"), ("h5", "H5端"), ("other", "其他端"),
    ]
    created_ids: dict[str, int] = {}
    for app_type, name in types:
        r = client.post(
            url, json={"project_id": pid, "name": name, "app_type": app_type,
                       "package_name": f"com.test.{app_type}", "description": "验收"},
            headers=auth_headers,
        )
        assert r.status_code == 200, (app_type, r.text)
        assert r.json()["data"]["app_type"] == app_type
        created_ids[app_type] = r.json()["data"]["id"]

    # 详情 / 列表（项目、类型、关键字筛选 + 分页）
    web_id = created_ids["web"]
    assert client.get(f"{url}/{web_id}", headers=auth_headers).json()["data"]["name"] == "Web端"
    all_items = client.get(url, params={"project_id": pid, "page_size": 50}, headers=auth_headers).json()["data"]
    assert all_items["total"] >= len(types)
    assert client.get(url, params={"project_id": pid, "app_type": "ios"}, headers=auth_headers).json()["data"]["total"] == 1
    assert client.get(url, params={"project_id": pid, "keyword": "微信"}, headers=auth_headers).json()["data"]["total"] == 1

    # 编辑
    updated = client.put(f"{url}/{web_id}", json={"name": "Web端-改名", "description": "已更新"}, headers=auth_headers)
    assert updated.status_code == 200
    assert updated.json()["data"]["name"] == "Web端-改名"
    assert updated.json()["data"]["app_type"] == "web"

    # 非法类型 / 同名冲突 / 项目不存在
    assert client.post(url, json={"project_id": pid, "name": "非法", "app_type": "desktop"}, headers=auth_headers).status_code == 409
    assert client.post(url, json={"project_id": pid, "name": "Web端-改名", "app_type": "web"}, headers=auth_headers).status_code == 409
    assert client.post(url, json={"project_id": 99999999, "name": "x", "app_type": "web"}, headers=auth_headers).status_code == 404
    assert client.put(f"{url}/{web_id}", json={"app_type": "desktop"}, headers=auth_headers).status_code == 409

    # 删除
    assert client.delete(f"{url}/{web_id}", headers=auth_headers).status_code == 200
    assert client.get(f"{url}/{web_id}", headers=auth_headers).status_code == 404
    assert client.delete(f"{url}/{web_id}", headers=auth_headers).status_code == 404


# ─── 认证与登录页面依赖接口 ─────────────────────────────────────
def test_auth_login_and_me(client, auth_headers):
    login = client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123456"})
    assert login.status_code == 200
    _assert_envelope(login.json())
    data = login.json()["data"]
    assert data["token_type"] == "bearer" and data["access_token"]
    assert data["user"]["role"] == "admin"
    assert client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong"}).status_code == 401
    me = client.get("/api/v1/auth/me", headers=auth_headers)
    assert me.status_code == 200
    assert me.json()["data"]["username"] == "admin"
