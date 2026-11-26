"""SQLite storage for received SMS messages with deduplication and 0600 permissions."""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS sms (
    device TEXT NOT NULL,
    id TEXT NOT NULL,
    sender TEXT NOT NULL,
    ts TEXT NOT NULL,
    body TEXT NOT NULL,
    received_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    PRIMARY KEY (device, id)
);
CREATE INDEX IF NOT EXISTS idx_sms_ts ON sms(ts DESC);
CREATE INDEX IF NOT EXISTS idx_sms_device_ts ON sms(device, ts DESC);
"""


@dataclass(frozen=True)
class SmsRecord:
    device: str
    id: str
    sender: str
    ts: str
    body: str
    received_at: str


class SmsDatabase:
    """Thread-safe SQLite wrapper for storing and querying SMS messages."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        # Ensure restrictive permissions even before SQLite writes bytes.
        if not self.db_path.exists():
            fd = os.open(self.db_path, os.O_CREAT | os.O_RDWR, 0o600)
            os.close(fd)
        os.chmod(self.db_path, 0o600)

        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)
            conn.commit()
        os.chmod(self.db_path, 0o600)

    def insert_sms(self, *, device: str, msg_id: str, sender: str, ts: str, body: str) -> bool:
        """Insert a message. Returns True if newly inserted, False if duplicate."""
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO sms (device, id, sender, ts, body)
                VALUES (?, ?, ?, ?, ?)
                """,
                (device, msg_id, sender, ts, body),
            )
            conn.commit()
            return cur.rowcount == 1

    def list_messages(
        self,
        *,
        limit: int = 20,
        device: str | None = None,
        sender: str | None = None,
        search: str | None = None,
    ) -> list[SmsRecord]:
        """Return latest messages matching optional filters."""
        clauses: list[str] = []
        params: list[object] = []

        if device:
            clauses.append("device = ?")
            params.append(device)
        if sender:
            clauses.append("sender LIKE ?")
            params.append(f"%{sender}%")
        if search:
            clauses.append("(body LIKE ? OR sender LIKE ?)")
            params.extend([f"%{search}%", f"%{search}%"])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT device, id, sender, ts, body, received_at
            FROM sms
            {where_sql}
            ORDER BY ts DESC, received_at DESC
            LIMIT ?
        """
        params.append(max(1, limit))

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        return [
            SmsRecord(
                device=row["device"],
                id=row["id"],
                sender=row["sender"],
                ts=row["ts"],
                body=row["body"],
                received_at=row["received_at"],
            )
            for row in rows
        ]
