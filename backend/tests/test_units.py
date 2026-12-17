"""单元测试：解析、脱敏、持久化队列、断言引擎。"""
from __future__ import annotations

import os
import sys
import tempfile
import uuid

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "mitm_addon"))

from buffer import DurableQueue  # noqa: E402
from parse import extract_structure, normalize_path, parse_body, parse_request  # noqa: E402
from redact import redact_headers, redact_json  # noqa: E402

from app.executor.assertions import evaluate  # noqa: E402


def test_normalize_path_conservative():
    template, candidates = normalize_path("/api/users/12345/order/uuid")
    assert template == "/api/users/{id}/order/uuid", template
    assert len(candidates) == 1
    assert candidates[0]["kind"] == "id"
    # 普通英文段不能被误判为动态参数
    assert "{order}" not in template


def test_parse_body_and_structure():
    assert parse_body('{"a":1}', "application/json") == {"a": 1}
    assert parse_body("a=1&b=2", "application/x-www-form-urlencoded") == {"a": "1", "b": "2"}
    assert parse_body("plain", "text/plain") == "plain"
    assert extract_structure({"a": [{"b": 1}]})["properties"]["a"]["type"] == "array"


def test_parse_request_params():
    parsed = parse_request(
        "POST",
        "https://api.example.com/v1/users/42?token=abc&page=2",
        {"Content-Type": "application/json"},
        '{"password":"secret","name":"张三"}',
        2 * 1024 * 1024,
    )
    assert parsed["path_template"] == "/v1/users/{id}"
    names = {p["name"] for p in parsed["params"]}
    assert {"token", "page", "password", "name"} <= names
    assert all(p["required_inferred"] is False for p in parsed["params"])


def test_redaction_nested_and_headers():
    data, paths = redact_json({"password": "p", "nested": {"access_token": "t"}, "ok": 1})
    assert data["password"] == "***REDACTED***"
    assert data["nested"]["access_token"] == "***REDACTED***"
    assert data["ok"] == 1
    assert "$.nested.access_token" in paths
    headers, hpaths = redact_headers({"Authorization": "Bearer abc", "X-Trace": "t1"})
    assert headers["Authorization"] == "***REDACTED***"
    assert headers["X-Trace"] == "t1"
    assert hpaths


def test_durable_queue_idempotency_and_retry():
    with tempfile.TemporaryDirectory() as tmp:
        q = DurableQueue(os.path.join(tmp, "q.db"), max_retries=3, backoff_base=0.01)
        key = uuid.uuid4().hex
        assert q.enqueue(key, {"a": 1}) is True
        assert q.enqueue(key, {"a": 2}) is False  # 幂等
        assert q.claim(10) == []  # ready=False 的请求阶段记录不上报
        q.upsert(key, {"a": 3})
        claimed = q.claim(10)
        assert len(claimed) == 1 and claimed[0]["payload"] == {"a": 3}
        assert q.claim(10) == []  # inflight 不可重复领取
        q.fail(claimed[0]["seq"], "network error", claimed[0]["attempts"])
        assert q.stats().get("pending", 0) == 1
        import time
        for _ in range(10):
            time.sleep(0.05)  # 等待指数退避窗口到期
            again = q.claim(10)
            if again:
                q.fail(again[0]["seq"], "still down", again[0]["attempts"])
        assert q.stats().get("dead", 0) == 1
        assert q.dead_letters()[0]["idempotency_key"] == key


def test_assertion_engine_types_and_security():
    results = evaluate(
        [
            {"type": "status_code", "op": "eq", "expected": 200},
            {"type": "jsonpath", "path": "$.data.id", "op": "eq", "expected": 1},
            {"type": "contains", "expected": "success"},
            {"type": "response_time", "op": "lt", "expected": 1000},
            {"type": "python", "expected": "os.system('rm -rf /')"},
        ],
        status_code=200,
        headers={},
        body='{"code":0,"message":"success"}',
        json_body={"code": 0, "data": {"id": 1}, "message": "success"},
        duration_ms=50,
    )
    assert [r["passed"] for r in results[:4]] == [True, True, True, True]
    assert results[4]["passed"] is False
    assert "禁止" in results[4]["message"]


def test_assertion_schema():
    results = evaluate(
        [{"type": "schema", "expected": {"type": "object", "properties": {"id": {"type": "integer"}}}}],
        status_code=200, headers={}, body="", json_body={"id": 1}, duration_ms=1,
    )
    assert results[0]["passed"] is True
