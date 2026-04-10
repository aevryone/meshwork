"""SQLite storage backend."""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
import time
from typing import Any

from meshwork.storage import StorageBase

logger = logging.getLogger("meshwork")

_SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "schema.sql")


class SQLiteStorage(StorageBase):
    """SQLite storage backend with automatic reconnection on transient errors.

    Lock ordering: this is the leaf lock.  ContextBroker._lock and
    ConversationMemory._lock may be held by callers — never acquire
    either of those while holding self._lock.
    """

    def __init__(self, db_path: str = "meshwork.db"):
        self._db_path = db_path
        self._lock = threading.Lock()
        self._conn: sqlite3.Connection | None = None
        self._closed = False
        self._connect()
        self._init_schema()

    def _connect(self) -> None:
        self._conn = sqlite3.connect(self._db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row

    def _reconnect_if_needed(self) -> None:
        """Attempt to reconnect after a transient SQLite error.

        Called inside self._lock.  If the connection is dead (disk
        error, WAL corruption recovered, etc.), close and re-open.
        """
        if self._closed:
            raise sqlite3.ProgrammingError("Storage is closed")
        try:
            self._conn.execute("SELECT 1")
        except Exception:
            logger.warning("SQLite connection unhealthy — reconnecting to %s", self._db_path)
            try:
                self._conn.close()
            except Exception:
                pass
            self._connect()

    def _init_schema(self) -> None:
        with open(_SCHEMA_PATH) as f:
            schema = f.read()
        with self._lock:
            self._conn.executescript(schema)

    def save_message(self, channel: str, message: dict[str, Any]) -> None:
        with self._lock:
            self._reconnect_if_needed()
            self._conn.execute(
                "INSERT INTO messages (id, channel, type, sender, recipient, content, context, timestamp, reply_to, require_ack, ack_deadline) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    message["id"],
                    channel,
                    message["type"],
                    message["sender"],
                    message.get("recipient", ""),
                    message.get("content", ""),
                    json.dumps(message.get("context", {})),
                    message["timestamp"],
                    message.get("reply_to", ""),
                    1 if message.get("require_ack") else 0,
                    message.get("ack_deadline", 0.0),
                ),
            )
            self._conn.commit()

    def get_messages(self, channel: str, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            self._reconnect_if_needed()
            rows = self._conn.execute(
                "SELECT * FROM messages WHERE channel = ? ORDER BY timestamp DESC LIMIT ?",
                (channel, limit),
            ).fetchall()
        return [self._row_to_message(row) for row in reversed(rows)]

    def save_context_entry(self, entry: dict[str, Any]) -> None:
        with self._lock:
            self._reconnect_if_needed()
            self._conn.execute(
                "INSERT INTO context_history (key, value, version, updated_by, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    entry["key"],
                    json.dumps(entry["value"]),
                    entry["version"],
                    entry.get("updated_by", ""),
                    entry["updated_at"],
                ),
            )
            self._conn.commit()

    def get_context_entries(self, key: str, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            self._reconnect_if_needed()
            rows = self._conn.execute(
                "SELECT * FROM context_history WHERE key = ? ORDER BY version DESC LIMIT ?",
                (key, limit),
            ).fetchall()
        return [self._row_to_context(row) for row in reversed(rows)]

    def get_latest_context(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            self._reconnect_if_needed()
            row = self._conn.execute(
                "SELECT * FROM context_history WHERE key = ? ORDER BY version DESC LIMIT 1",
                (key,),
            ).fetchone()
        if row is None:
            return None
        return self._row_to_context(row)

    def save_workflow_state(self, workflow_id: str, state: dict[str, Any]) -> None:
        with self._lock:
            self._reconnect_if_needed()
            self._conn.execute(
                "INSERT OR REPLACE INTO workflow_state (workflow_id, state, updated_at) "
                "VALUES (?, ?, ?)",
                (workflow_id, json.dumps(state), time.time()),
            )
            self._conn.commit()

    def get_workflow_state(self, workflow_id: str) -> dict[str, Any] | None:
        with self._lock:
            self._reconnect_if_needed()
            row = self._conn.execute(
                "SELECT state FROM workflow_state WHERE workflow_id = ?",
                (workflow_id,),
            ).fetchone()
        if row is None:
            return None
        return json.loads(row["state"])

    def get_all_latest_context(self) -> list[dict[str, Any]]:
        with self._lock:
            self._reconnect_if_needed()
            rows = self._conn.execute(
                "SELECT ch.* FROM context_history ch "
                "INNER JOIN (SELECT key, MAX(version) as max_ver FROM context_history GROUP BY key) latest "
                "ON ch.key = latest.key AND ch.version = latest.max_ver"
            ).fetchall()
        return [self._row_to_context(row) for row in rows]

    def save_agent(self, agent: dict[str, Any]) -> None:
        with self._lock:
            self._reconnect_if_needed()
            self._conn.execute(
                "INSERT OR REPLACE INTO agents (name, capabilities, provider, model, status, metadata, id, registered_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    agent["name"],
                    json.dumps(agent.get("capabilities", [])),
                    agent.get("provider", ""),
                    agent.get("model", ""),
                    agent.get("status", "idle"),
                    json.dumps(agent.get("metadata", {})),
                    agent.get("id", ""),
                    time.time(),
                ),
            )
            self._conn.commit()

    def get_agents(self) -> list[dict[str, Any]]:
        with self._lock:
            self._reconnect_if_needed()
            rows = self._conn.execute("SELECT * FROM agents").fetchall()
        return [
            {
                "name": row["name"],
                "capabilities": json.loads(row["capabilities"]),
                "provider": row["provider"],
                "model": row["model"],
                "status": row["status"],
                "metadata": json.loads(row["metadata"]),
                "id": row["id"],
            }
            for row in rows
        ]

    def delete_agent(self, name: str) -> None:
        with self._lock:
            self._reconnect_if_needed()
            self._conn.execute("DELETE FROM agents WHERE name = ?", (name,))
            self._conn.commit()

    def save_dead_letter(self, channel: str, message: dict[str, Any]) -> None:
        with self._lock:
            self._reconnect_if_needed()
            self._conn.execute(
                "INSERT INTO dead_letters (id, channel, type, sender, recipient, content, context, timestamp, reply_to, dead_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    message["id"],
                    channel,
                    message["type"],
                    message["sender"],
                    message.get("recipient", ""),
                    message.get("content", ""),
                    json.dumps(message.get("context", {})),
                    message["timestamp"],
                    message.get("reply_to", ""),
                    time.time(),
                ),
            )
            self._conn.commit()

    def get_dead_letters(self, channel: str) -> list[dict[str, Any]]:
        with self._lock:
            self._reconnect_if_needed()
            rows = self._conn.execute(
                "SELECT * FROM dead_letters WHERE channel = ? ORDER BY dead_at",
                (channel,),
            ).fetchall()
        return [self._row_to_message(row) for row in rows]

    def get_channels(self) -> list[str]:
        with self._lock:
            self._reconnect_if_needed()
            rows = self._conn.execute(
                "SELECT DISTINCT channel FROM messages ORDER BY channel"
            ).fetchall()
        return [row["channel"] for row in rows]

    def close(self) -> None:
        self._closed = True
        self._conn.close()

    @staticmethod
    def _row_to_message(row: sqlite3.Row) -> dict[str, Any]:
        d = {
            "id": row["id"],
            "channel": row["channel"],
            "type": row["type"],
            "sender": row["sender"],
            "recipient": row["recipient"],
            "content": row["content"],
            "context": json.loads(row["context"]),
            "timestamp": row["timestamp"],
            "reply_to": row["reply_to"],
        }
        # Ack fields — present in messages table, absent in dead_letters table
        keys = row.keys()
        if "require_ack" in keys:
            d["require_ack"] = bool(row["require_ack"])
            d["ack_deadline"] = row["ack_deadline"] or 0.0
        return d

    @staticmethod
    def _row_to_context(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "key": row["key"],
            "value": json.loads(row["value"]),
            "version": row["version"],
            "updated_by": row["updated_by"],
            "updated_at": row["updated_at"],
        }
