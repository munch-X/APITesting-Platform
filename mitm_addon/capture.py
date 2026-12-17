"""mitmproxy 采集插件（独立 Addon）。

用法：
  mitmdump -s mitm_addon/capture.py \
    --listen-port 8888 --set flow_detail=0
  # 环境变量配置见 config.py / .env.example

设计要点：
  - 请求/响应分别处理，HTTPFlow.metadata 承载中间状态；
  - 所有记录先入本地 SQLite 持久化队列，再由后台线程上报；
  - 后端不可用时流量不丢失，恢复后幂等补传。
"""
from __future__ import annotations

import logging
import os
import sys
from datetime import datetime, timezone
from typing import Any

# mitmdump -s 以文件方式加载，需要显式把同目录加入 sys.path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mitmproxy import http  # noqa: E402

from buffer import DurableQueue  # noqa: E402
from config import CaptureConfig  # noqa: E402
from parse import (  # noqa: E402
    content_type_of,
    decode_body,
    fingerprint,
    new_flow_id,
    parse_request,
    parse_response,
)
from redact import redact_headers, redact_json, redact_text  # noqa: E402
from uploader import Uploader  # noqa: E402

try:
    from mitmproxy import websocket as ws_api  # noqa: F401
except ImportError:  # pragma: no cover
    ws_api = None  # type: ignore[assignment]


def _iso(ts: float | None) -> str:
    if not ts:
        return ""
    return datetime.fromtimestamp(ts, timezone.utc).isoformat().replace("+00:00", "Z")


class CaptureAddon:
    def __init__(self) -> None:
        self.config = CaptureConfig()
        self.queue = DurableQueue(
            self.config.buffer_db,
            max_retries=self.config.max_retries,
        )
        self.uploader: Uploader | None = None
        # mitmproxy 12+ 已移除 ctx.log，标准 logging 会接入 mitmdump 日志面板
        self.logger = logging.getLogger("mitm-capture")
        self.captured = 0
        self.filtered = 0

    # ─── mitmproxy 生命周期 ────────────────────────────────────────
    def running(self) -> None:
        if self.uploader is None:
            self.uploader = Uploader(self.queue, self.config, self.logger)
            self.uploader.start()
            self.logger.info(
                "采集插件启动 capture_id=%s project=%s app=%s 白名单=%s 黑名单=%s",
                self.config.capture_id, self.config.project_id,
                self.config.application_id, self.config.domain_whitelist,
                self.config.domain_blacklist,
            )

    def done(self) -> None:
        if self.uploader is not None:
            self.uploader.stop()
            self.uploader = None
        self.logger.info(
            "采集插件结束：捕获=%d 过滤=%d 队列=%s",
            self.captured, self.filtered, self.queue.stats(),
        )

    # ─── HTTP ─────────────────────────────────────────────────────
    def request(self, flow: http.HTTPFlow) -> None:
        try:
            host = flow.request.host
            path = flow.request.path
            method = flow.request.method
            if not self.config.should_capture(host, path, method):
                self.filtered += 1
                return
            parsed = parse_request(
                method, flow.request.pretty_url, dict(flow.request.headers),
                self._safe_text(flow.request.content), self.config.max_body_size,
            )
            req_headers, header_hits = redact_headers(
                dict(flow.request.headers), self.config.sensitive_keys
            )
            body_redacted, body_hits = self._redact_body(
                parsed["body"], parsed["content_type"]
            )
            # 关键：参数样本也必须来自脱敏后的 body，否则密码会经 api_parameters 泄漏
            safe_parsed = parse_request(
                method, flow.request.pretty_url, req_headers,
                body_redacted, self.config.max_body_size,
            )
            record: dict[str, Any] = {
                "flow_id": new_flow_id(),
                "capture_id": self.config.capture_id,
                "project_id": self.config.project_id,
                "application_id": self.config.application_id,
                "method": parsed["method"],
                "url": parsed["url"],
                "host": parsed["host"],
                "path": parsed["path"],
                "query": parsed["query"],
                "query_string": parsed["query_string"],
                "path_template": parsed["path_template"],
                "dynamic_segments": parsed["dynamic_segments"],
                "http_version": getattr(flow.request, "http_version", "") or "",
                "protocol": "wss" if flow.request.scheme == "wss" else (
                    "https" if flow.request.scheme == "https" else "http"
                ),
                "content_type": parsed["content_type"],
                "request_headers": req_headers,
                "request_body": body_redacted,
                "request_body_encoding": "utf-8",
                "request_structure": safe_parsed["structure"],
                "request_params": safe_parsed["params"],
                "is_graphql": parsed["is_graphql"],
                "request_size": len(flow.request.content or b""),
                "started_at": _iso(flow.request.timestamp_start),
                "redacted_fields": header_hits + body_hits,
                "fingerprint": fingerprint(
                    self.config.project_id, method, host, parsed["path_template"]
                ),
            }
            flow.metadata["capture_record"] = record
            self._enqueue(record)
        except Exception as exc:  # 采集绝不影响代理主链路
            self.logger.error("采集 request 异常: %s", exc)

    def response(self, flow: http.HTTPFlow) -> None:
        try:
            record = flow.metadata.get("capture_record")
            if record is None or flow.response is None:
                return
            resp = flow.response
            text, is_binary, truncated, encoding = decode_body(
                resp.content, self.config.max_body_size
            )
            headers, header_hits = redact_headers(dict(resp.headers), self.config.sensitive_keys)
            body_redacted, body_hits = self._redact_body(text, content_type_of(dict(resp.headers)))
            parsed = parse_response(dict(resp.headers), text)
            record.update(
                {
                    "response_status": resp.status_code,
                    "response_headers": headers,
                    "response_body": body_redacted,
                    "response_body_encoding": encoding,
                    "response_structure": parsed["structure"],
                    "response_size": len(resp.content or b""),
                    "finished_at": _iso(resp.timestamp_end),
                    "duration_ms": int(
                        max(0.0, (resp.timestamp_end - flow.request.timestamp_start)) * 1000
                    ),
                    "is_binary": is_binary or record.get("is_binary", False),
                    "body_truncated": truncated,
                    "redacted_fields": list(record.get("redacted_fields", [])) + header_hits + body_hits,
                }
            )
            self._enqueue(record, update=True)
        except Exception as exc:
            self.logger.error("采集 response 异常: %s", exc)

    def error(self, flow: http.HTTPFlow) -> None:
        record = flow.metadata.get("capture_record")
        if record is None:
            return
        record["error_message"] = str(flow.error or "unknown error")[:1000]
        record["finished_at"] = _iso(flow.request.timestamp_end)
        self._enqueue(record, update=True)

    # ─── WebSocket ────────────────────────────────────────────────
    def websocket_start(self, flow: http.HTTPFlow) -> None:
        if not self.config.capture_websocket:
            return
        req = flow.request
        record = {
            "flow_id": new_flow_id(),
            "capture_id": self.config.capture_id,
            "project_id": self.config.project_id,
            "application_id": self.config.application_id,
            "method": "WS",
            "url": req.pretty_url,
            "host": req.host,
            "path": req.path,
            "query": {},
            "query_string": "",
            "path_template": req.path.split("?")[0],
            "dynamic_segments": [],
            "http_version": "WS",
            "protocol": "wss" if req.scheme == "wss" else "ws",
            "content_type": "application/websocket",
            "request_headers": redact_headers(dict(req.headers), self.config.sensitive_keys)[0],
            "request_body": "",
            "response_status": 101,
            "response_headers": {},
            "response_body": "",
            "started_at": _iso(req.timestamp_start),
            "redacted_fields": [],
            "fingerprint": fingerprint(
                self.config.project_id, "WS", req.host, req.path.split("?")[0]
            ),
        }
        flow.metadata["capture_ws_record"] = record
        self._enqueue(record)

    def websocket_message(self, flow: http.HTTPFlow) -> None:
        if not self.config.capture_websocket:
            return
        record = flow.metadata.get("capture_ws_record")
        if record is None or not flow.websocket:
            return
        try:
            msg = flow.websocket.messages[-1]
            content = msg.content if isinstance(msg.content, str) else msg.content.decode("utf-8", "replace")
            key = "request_body" if msg.from_client else "response_body"
            record[key] = (record.get(key, "") + "\n" + redact_text(content))[-self.config.max_body_size:]
            self._enqueue(record, update=True)
        except Exception as exc:
            self.logger.debug("WebSocket 消息采集跳过: %s", exc)

    # ─── 内部工具 ────────────────────────────────────────────────
    def _safe_text(self, content: bytes | None) -> str:
        if not content:
            return ""
        raw = content[: self.config.max_body_size]
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return raw.decode("latin-1")

    def _redact_body(self, text: str, content_type: str) -> tuple[str, list[str]]:
        if not text:
            return "", []
        if "json" in content_type:
            import json

            try:
                data = json.loads(text)
                redacted, hits = redact_json(data, self.config.sensitive_keys)
                return json.dumps(redacted, ensure_ascii=False), hits
            except (ValueError, TypeError):
                pass
        if "x-www-form-urlencoded" in content_type:
            from urllib.parse import parse_qsl, urlencode

            pairs = parse_qsl(text, keep_blank_values=True)
            hits = [f"$.body.{k}" for k, _ in pairs if any(
                s in k.lower() for s in self.config.sensitive_keys
            )]
            safe = [(k, "***REDACTED***" if any(s in k.lower() for s in self.config.sensitive_keys) else v)
                    for k, v in pairs]
            return urlencode(safe), hits
        return redact_text(text, self.config.sensitive_keys), []

    def _enqueue(self, record: dict[str, Any], update: bool = False) -> None:
        """请求与响应阶段写入同一 idempotency_key，实现覆盖式合并。"""
        key = record["flow_id"]
        if update:
            # 响应/错误到达后覆盖同一幂等键，并标记为可上报
            self.queue.upsert(key, record)
        else:
            # 请求阶段先落盘但不上报，避免只拿到半个请求
            added = self.queue.enqueue(key, record, ready=False)
            if added:
                self.captured += 1


addons = [CaptureAddon()]
