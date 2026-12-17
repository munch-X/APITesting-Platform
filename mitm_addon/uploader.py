"""后台上报线程：批量上报、失败指数退避、令牌失效告警。"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from typing import Any

from buffer import DurableQueue
from config import CaptureConfig


class Uploader(threading.Thread):
    def __init__(self, queue: DurableQueue, config: CaptureConfig, logger: Any) -> None:
        super().__init__(name="capture-uploader", daemon=True)
        self.queue = queue
        self.config = config
        self.logger = logger
        self._stop_event = threading.Event()
        self.url = f"{config.api_base.rstrip('/')}/capture/flows/batch"

    def stop(self, timeout: float = 5.0) -> None:
        self._stop_event.set()
        self.join(timeout=timeout)

    def run(self) -> None:
        self.logger.info("上报线程启动 -> %s", self.url)
        while not self._stop_event.is_set():
            try:
                self._flush()
            except Exception as exc:  # 上报线程永不因异常退出
                self.logger.error("上报线程异常: %s", exc)
            self._stop_event.wait(self.config.upload_interval)
        # 退出前尽力再刷一次，避免残留
        try:
            self._flush()
        except Exception:  # pragma: no cover
            pass
        self.logger.info("上报线程已停止，队列状态=%s", self.queue.stats())

    def _flush(self) -> None:
        batch = self.queue.claim(self.config.batch_size)
        if not batch:
            return
        payload = {
            "capture_id": self.config.capture_id,
            "flows": [item["payload"] for item in batch],
        }
        try:
            status, body = self._post(payload)
        except Exception as exc:
            self.logger.warning("上报失败(网络): %s，%d 条重新入队", exc, len(batch))
            for item in batch:
                self.queue.fail(item["seq"], str(exc), item["attempts"])
            return

        if 200 <= status < 300:
            self.logger.info("上报成功 %d 条", len(batch))
            for item in batch:
                self.queue.ack(item["seq"])
            return

        if status in (401, 403):
            self.logger.error("采集令牌无效(%s)，请核对 CAPTURE_API_TOKEN", status)
        if 400 <= status < 500 and status not in (408, 429):
            self.logger.error("永久错误(%s) %d 条转入死信队列: %s", status, len(batch), body[:200])
            for item in batch:
                self.queue.fail(
                    item["seq"], f"HTTP {status}: {body[:200]}", self.config.max_retries - 1
                )
            return
        self.logger.warning("可重试错误(%s) %d 条", status, len(batch))
        for item in batch:
            self.queue.fail(item["seq"], f"HTTP {status}: {body[:200]}", item["attempts"])

    def _post(self, payload: dict[str, Any]) -> tuple[int, str]:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            self.url,
            data=data,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "X-Capture-Token": self.config.api_token,
                "User-Agent": "mitmproxy-capture-addon/1.0",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return resp.status, resp.read(4096).decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read(4096).decode("utf-8", "replace")
