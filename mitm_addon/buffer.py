"""本地 SQLite 持久化队列：后端暂时不可用时绝不丢流量。

特性：WAL + 原子领取 + 指数退避 + 幂等键 + 死信队列 + 可恢复。
"""
from __future__ import annotations

import json
import os
import random
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any


class DurableQueue:
    def __init__(self, db_path: str, max_retries: int = 8, backoff_base: float = 1.0,
                 backoff_cap: float = 60.0) -> None:
        p = Path(db_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = str(p)
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self.backoff_cap = backoff_cap
        self._lock = threading.RLock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS flow_queue (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    payload TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    next_retry_at REAL NOT NULL DEFAULT 0,
                    ready INTEGER NOT NULL DEFAULT 0,
                    last_error TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_queue_status_retry
                    ON flow_queue(status, next_retry_at);
                CREATE TABLE IF NOT EXISTS dead_letters (
                    seq INTEGER PRIMARY KEY,
                    idempotency_key TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    attempts INTEGER NOT NULL,
                    last_error TEXT NOT NULL,
                    dead_at REAL NOT NULL
                );
                """
            )

    def enqueue(self, key: str, payload: dict[str, Any], ready: bool = False) -> bool:
        """幂等入队：相同 idempotency_key 只入队一次。"""
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO flow_queue "
                "(idempotency_key, payload, status, attempts, next_retry_at, ready, created_at) "
                "VALUES (?, ?, 'pending', 0, 0, ?, ?)",
                (key, json.dumps(payload, ensure_ascii=False), 1 if ready else 0, time.time()),
            )
            return cur.rowcount > 0

    def upsert(self, key: str, payload: dict[str, Any]) -> None:
        """响应阶段覆盖同一条记录：只覆盖尚未 inflight 的行。"""
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    "SELECT seq, status FROM flow_queue WHERE idempotency_key=?", (key,)
                ).fetchone()
                if row is None:
                    conn.execute(
                        "INSERT INTO flow_queue "
                        "(idempotency_key, payload, status, attempts, next_retry_at, ready, created_at) "
                        "VALUES (?, ?, 'pending', 0, 0, 1, ?)",
                        (key, json.dumps(payload, ensure_ascii=False), time.time()),
                    )
                elif row["status"] == "pending":
                    conn.execute(
                        "UPDATE flow_queue SET payload=?, ready=1 WHERE seq=?",
                        (json.dumps(payload, ensure_ascii=False), row["seq"]),
                    )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def claim(self, limit: int = 50) -> list[dict[str, Any]]:
        """原子领取到期任务，标记为 inflight。"""
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                rows = conn.execute(
                    "SELECT seq, idempotency_key, payload, attempts FROM flow_queue "
                    "WHERE status='pending' AND ready=1 AND next_retry_at<=? "
                    "ORDER BY seq LIMIT ?",
                    (now, limit),
                ).fetchall()
                if rows:
                    conn.executemany(
                        "UPDATE flow_queue SET status='inflight' WHERE seq=?",
                        [(r["seq"],) for r in rows],
                    )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        result = []
        for r in rows:
            try:
                payload = json.loads(r["payload"])
            except (ValueError, TypeError):
                payload = {}
            result.append(
                {
                    "seq": r["seq"],
                    "key": r["idempotency_key"],
                    "payload": payload,
                    "attempts": r["attempts"],
                }
            )
        return result

    def ack(self, seq: int) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM flow_queue WHERE seq=?", (seq,))

    def fail(self, seq: int, error: str, attempts: int) -> None:
        next_attempts = attempts + 1
        with self._lock, self._connect() as conn:
            if next_attempts >= self.max_retries:
                row = conn.execute(
                    "SELECT idempotency_key, payload FROM flow_queue WHERE seq=?", (seq,)
                ).fetchone()
                if row:
                    conn.execute(
                        "INSERT OR REPLACE INTO dead_letters "
                        "(seq, idempotency_key, payload, attempts, last_error, dead_at) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (seq, row["idempotency_key"], row["payload"], next_attempts,
                         error[:1000], time.time()),
                    )
                conn.execute("DELETE FROM flow_queue WHERE seq=?", (seq,))
                return
            delay = min(self.backoff_base * (2 ** attempts), self.backoff_cap)
            delay *= 0.8 + random.random() * 0.4  # 抖动，避免惊群
            conn.execute(
                "UPDATE flow_queue SET status='pending', attempts=?, next_retry_at=?, "
                "last_error=? WHERE seq=?",
                (next_attempts, time.time() + delay, error[:1000], seq),
            )

    def stats(self) -> dict[str, int]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT status, COUNT(*) AS n FROM flow_queue GROUP BY status"
            ).fetchall()
            result = {r["status"]: int(r["n"]) for r in rows}
            result["dead"] = int(
                conn.execute("SELECT COUNT(*) FROM dead_letters").fetchone()[0]
            )
            return result

    def dead_letters(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM dead_letters ORDER BY dead_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def retry_dead(self, seq: int) -> bool:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM dead_letters WHERE seq=?", (seq,)
            ).fetchone()
            if row is None:
                return False
            conn.execute(
                "INSERT OR REPLACE INTO flow_queue "
                "(seq, idempotency_key, payload, status, attempts, next_retry_at, ready, created_at) "
                "VALUES (?, ?, ?, 'pending', 0, 0, 1, ?)",
                (row["seq"], row["idempotency_key"], row["payload"], time.time()),
            )
            conn.execute("DELETE FROM dead_letters WHERE seq=?", (seq,))
            return True
