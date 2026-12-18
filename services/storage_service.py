"""SQLite persistence for RecallDesk AI chat history, triage intelligence, and analytics."""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator


def utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


class StorageService:
    """Manages local SQLite storage for customer profiles, sessions, messages, and logs."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        db_dir = os.path.dirname(os.path.abspath(db_path))
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)
        self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def _ensure_columns(conn: sqlite3.Connection, table: str, columns: dict[str, str]) -> None:
        existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        for col_name, col_def in columns.items():
            if col_name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}")

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS customers (
                    customer_id TEXT PRIMARY KEY,
                    label TEXT NOT NULL DEFAULT '',
                    display_name TEXT NOT NULL DEFAULT '',
                    preferred_channel TEXT NOT NULL DEFAULT '',
                    business_context TEXT NOT NULL DEFAULT '',
                    last_category TEXT NOT NULL DEFAULT '',
                    last_sentiment TEXT NOT NULL DEFAULT '',
                    last_priority TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    customer_id TEXT NOT NULL,
                    title TEXT NOT NULL DEFAULT 'Support Conversation',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    customer_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    recalled_memories_json TEXT NOT NULL DEFAULT '[]',
                    retain_status_json TEXT NOT NULL DEFAULT '{}',
                    triage_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (session_id) REFERENCES sessions(session_id)
                );

                CREATE TABLE IF NOT EXISTS activity_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    customer_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    details_json TEXT NOT NULL DEFAULT '{}',
                    duration_ms INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'ok',
                    created_at TEXT NOT NULL
                );
                """
            )
            self._ensure_columns(
                conn,
                "customers",
                {
                    "display_name": "TEXT NOT NULL DEFAULT ''",
                    "preferred_channel": "TEXT NOT NULL DEFAULT ''",
                    "business_context": "TEXT NOT NULL DEFAULT ''",
                    "last_category": "TEXT NOT NULL DEFAULT ''",
                    "last_sentiment": "TEXT NOT NULL DEFAULT ''",
                    "last_priority": "TEXT NOT NULL DEFAULT ''",
                },
            )
            self._ensure_columns(
                conn,
                "messages",
                {"triage_json": "TEXT NOT NULL DEFAULT '{}'"},
            )

            now = utc_now_iso()
            # Ensure demo customer_001 exists in the directory (with zero fake memories)
            conn.execute(
                """
                INSERT OR IGNORE INTO customers (customer_id, label, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                ("customer_001", "Demo Customer", now, now),
            )

    def ensure_customer(self, customer_id: str, label: str = "") -> dict[str, Any]:
        """Create a customer record if missing and return its summary."""
        clean_id = customer_id.strip()
        now = utc_now_iso()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM customers WHERE customer_id = ?", (clean_id,)
            ).fetchone()
            if row is None:
                conn.execute(
                    """
                    INSERT INTO customers (customer_id, label, created_at, updated_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (clean_id, label.strip(), now, now),
                )
            elif label.strip() and not row["label"]:
                conn.execute(
                    "UPDATE customers SET label = ?, updated_at = ? WHERE customer_id = ?",
                    (label.strip(), now, clean_id),
                )
        return self.get_customer_summary(clean_id)

    def update_customer_insights(self, customer_id: str, triage: dict[str, Any]) -> None:
        """Persist real customer profile insights learned from conversations & Hindsight memories."""
        if not triage:
            return
        now = utc_now_iso()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM customers WHERE customer_id = ?", (customer_id,)
            ).fetchone()
            if row is None:
                return
            display_name = triage.get("customer_name") or row["display_name"]
            preferred_channel = triage.get("preferred_channel") or row["preferred_channel"]
            business_context = triage.get("business_context") or row["business_context"]
            last_category = triage.get("category") or row["last_category"]
            last_sentiment = triage.get("sentiment") or row["last_sentiment"]
            last_priority = triage.get("priority") or row["last_priority"]
            conn.execute(
                """
                UPDATE customers
                SET display_name = ?, preferred_channel = ?, business_context = ?,
                    last_category = ?, last_sentiment = ?, last_priority = ?, updated_at = ?
                WHERE customer_id = ?
                """,
                (
                    display_name,
                    preferred_channel,
                    business_context,
                    last_category,
                    last_sentiment,
                    last_priority,
                    now,
                    customer_id,
                ),
            )

    def list_customers(self) -> list[dict[str, Any]]:
        """Return all customers ordered by most recent activity."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    c.*,
                    COUNT(DISTINCT s.session_id) AS session_count,
                    COUNT(m.id) AS message_count
                FROM customers c
                LEFT JOIN sessions s ON s.customer_id = c.customer_id
                LEFT JOIN messages m ON m.customer_id = c.customer_id
                GROUP BY c.customer_id
                ORDER BY CASE WHEN c.customer_id = 'customer_001' THEN 0 ELSE 1 END, c.updated_at DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def get_customer_summary(self, customer_id: str) -> dict[str, Any]:
        """Return profile statistics for one customer."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    c.*,
                    COUNT(DISTINCT s.session_id) AS session_count,
                    COUNT(m.id) AS message_count
                FROM customers c
                LEFT JOIN sessions s ON s.customer_id = c.customer_id
                LEFT JOIN messages m ON m.customer_id = c.customer_id
                WHERE c.customer_id = ?
                GROUP BY c.customer_id
                """,
                (customer_id,),
            ).fetchone()
        if row is None:
            return {
                "customer_id": customer_id,
                "label": "",
                "display_name": "",
                "preferred_channel": "",
                "business_context": "",
                "last_category": "",
                "last_sentiment": "",
                "last_priority": "",
                "created_at": utc_now_iso(),
                "updated_at": utc_now_iso(),
                "session_count": 0,
                "message_count": 0,
            }
        return dict(row)

    def create_session(self, customer_id: str, title: str = "") -> dict[str, Any]:
        """Create a new conversation session for a customer."""
        self.ensure_customer(customer_id)
        now = utc_now_iso()
        with self._connect() as conn:
            count_row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM sessions WHERE customer_id = ?",
                (customer_id,),
            ).fetchone()
            session_num = (count_row["cnt"] if count_row else 0) + 1
            session_title = title.strip() or f"Conversation #{session_num}"
            session_id = f"sess-{uuid.uuid4().hex[:12]}"
            conn.execute(
                """
                INSERT INTO sessions (session_id, customer_id, title, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (session_id, customer_id, session_title, now, now),
            )
            conn.execute(
                "UPDATE customers SET updated_at = ? WHERE customer_id = ?",
                (now, customer_id),
            )
        return {
            "session_id": session_id,
            "customer_id": customer_id,
            "title": session_title,
            "created_at": now,
            "updated_at": now,
        }

    def get_or_create_latest_session(self, customer_id: str) -> dict[str, Any]:
        """Return the most recent session for a customer, or create one if none exist."""
        self.ensure_customer(customer_id)
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM sessions
                WHERE customer_id = ?
                ORDER BY updated_at DESC, rowid DESC
                LIMIT 1
                """,
                (customer_id,),
            ).fetchone()
        if row is not None:
            return dict(row)
        return self.create_session(customer_id)

    def list_sessions(self, customer_id: str) -> list[dict[str, Any]]:
        """Return all sessions for a customer ordered newest first."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    s.*,
                    COUNT(m.id) AS message_count
                FROM sessions s
                LEFT JOIN messages m ON m.session_id = s.session_id
                WHERE s.customer_id = ?
                GROUP BY s.session_id
                ORDER BY s.updated_at DESC, s.rowid DESC
                """,
                (customer_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_session_messages(self, session_id: str) -> list[dict[str, Any]]:
        """Return messages inside a session ordered chronologically."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM messages
                WHERE session_id = ?
                ORDER BY id ASC
                """,
                (session_id,),
            ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["recalled_memories"] = json.loads(item.pop("recalled_memories_json", "[]"))
            item["retain_status"] = json.loads(item.pop("retain_status_json", "{}"))
            item["triage"] = json.loads(item.pop("triage_json", "{}"))
            result.append(item)
        return result

    def add_message(
        self,
        session_id: str,
        customer_id: str,
        role: str,
        content: str,
        recalled_memories: list[dict[str, Any]] | None = None,
        retain_status: dict[str, Any] | None = None,
        triage: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Store a chat message in SQLite and update timestamps."""
        now = utc_now_iso()
        recalled_json = json.dumps(recalled_memories or [])
        retain_json = json.dumps(retain_status or {})
        triage_json = json.dumps(triage or {})
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO messages (
                    session_id, customer_id, role, content,
                    recalled_memories_json, retain_status_json, triage_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (session_id, customer_id, role, content, recalled_json, retain_json, triage_json, now),
            )
            msg_id = cursor.lastrowid
            conn.execute(
                "UPDATE sessions SET updated_at = ? WHERE session_id = ?",
                (now, session_id),
            )
            conn.execute(
                "UPDATE customers SET updated_at = ? WHERE customer_id = ?",
                (now, customer_id),
            )
        return {
            "id": msg_id,
            "session_id": session_id,
            "customer_id": customer_id,
            "role": role,
            "content": content,
            "recalled_memories": recalled_memories or [],
            "retain_status": retain_status or {},
            "triage": triage or {},
            "created_at": now,
        }

    def log_activity(
        self,
        customer_id: str,
        event_type: str,
        summary: str,
        details: dict[str, Any] | None = None,
        duration_ms: int = 0,
        status: str = "ok",
    ) -> dict[str, Any]:
        """Record a Hindsight or Groq activity event."""
        now = utc_now_iso()
        details_json = json.dumps(details or {})
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO activity_logs (
                    customer_id, event_type, summary, details_json, duration_ms, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (customer_id, event_type, summary, details_json, duration_ms, status, now),
            )
            log_id = cursor.lastrowid
        return {
            "id": log_id,
            "customer_id": customer_id,
            "event_type": event_type,
            "summary": summary,
            "details": details or {},
            "duration_ms": duration_ms,
            "status": status,
            "created_at": now,
        }

    def list_activity_logs(self, customer_id: str | None = None, limit: int = 25) -> list[dict[str, Any]]:
        """Return recent memory/LLM activity logs."""
        with self._connect() as conn:
            if customer_id:
                rows = conn.execute(
                    """
                    SELECT * FROM activity_logs
                    WHERE customer_id = ?
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (customer_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM activity_logs
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        logs: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["details"] = json.loads(item.pop("details_json", "{}"))
            logs.append(item)
        return logs

    def get_analytics_summary(self) -> dict[str, Any]:
        """Compute live operational and memory analytics from persisted interactions."""
        with self._connect() as conn:
            totals = conn.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM customers) AS total_customers,
                    (SELECT COUNT(*) FROM sessions) AS total_sessions,
                    (SELECT COUNT(*) FROM messages) AS total_messages,
                    (SELECT COUNT(*) FROM messages WHERE role = 'assistant') AS total_replies
                """
            ).fetchone()

            perf_rows = conn.execute(
                """
                SELECT event_type, COUNT(*) AS cnt, AVG(duration_ms) AS avg_ms
                FROM activity_logs
                WHERE status = 'ok'
                GROUP BY event_type
                """
            ).fetchall()

            assistant_rows = conn.execute(
                """
                SELECT recalled_memories_json, triage_json
                FROM messages
                WHERE role = 'assistant'
                """
            ).fetchall()

        perf = {r["event_type"]: {"count": r["cnt"], "avg_ms": round(r["avg_ms"] or 0)} for r in perf_rows}

        memory_assisted_replies = 0
        total_memories_recalled = 0
        recurring_issues_detected = 0
        categories: dict[str, int] = {}
        priorities: dict[str, int] = {}

        for row in assistant_rows:
            recalled = json.loads(row["recalled_memories_json"] or "[]")
            triage = json.loads(row["triage_json"] or "{}")
            if recalled:
                memory_assisted_replies += 1
                total_memories_recalled += len(recalled)
            if triage.get("recurring_issue"):
                recurring_issues_detected += 1
            cat = triage.get("category")
            if cat:
                categories[cat] = categories.get(cat, 0) + 1
            prio = triage.get("priority")
            if prio:
                priorities[prio] = priorities.get(prio, 0) + 1

        total_replies = totals["total_replies"] if totals else 0
        memory_hit_rate = round((memory_assisted_replies / total_replies) * 100) if total_replies else 0

        return {
            "total_customers": totals["total_customers"] if totals else 0,
            "total_sessions": totals["total_sessions"] if totals else 0,
            "total_messages": totals["total_messages"] if totals else 0,
            "total_replies": total_replies,
            "memory_assisted_replies": memory_assisted_replies,
            "memory_hit_rate_pct": memory_hit_rate,
            "total_memories_recalled": total_memories_recalled,
            "recurring_issues_detected": recurring_issues_detected,
            "recall_calls": perf.get("RECALL", {}).get("count", 0),
            "retain_calls": perf.get("RETAIN", {}).get("count", 0),
            "avg_recall_ms": perf.get("RECALL", {}).get("avg_ms", 0),
            "avg_groq_ms": perf.get("GROQ", {}).get("avg_ms", 0),
            "avg_retain_ms": perf.get("RETAIN", {}).get("avg_ms", 0),
            "categories": categories,
            "priorities": priorities,
        }
