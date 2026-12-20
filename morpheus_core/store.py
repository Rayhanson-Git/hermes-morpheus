"""The proposal list, kept in the plugin's own SQLite file. Nothing here is ever deleted."""
from __future__ import annotations

import json
import sqlite3
import time
import uuid

# queued: found, waiting for a night with room.  pending: shown for the owner's Save or Skip.
# saving / undoing: a memory job has been scheduled.  saved / undone / rejected: settled.
STATUSES = ("queued", "pending", "saving", "saved", "undoing", "undone", "rejected")

SCHEMA = """
CREATE TABLE IF NOT EXISTS proposals (
    id TEXT PRIMARY KEY, text TEXT NOT NULL, target TEXT NOT NULL, status TEXT NOT NULL,
    evidence TEXT NOT NULL, days INTEGER NOT NULL, created_at REAL NOT NULL,
    shown_night TEXT, changed_at REAL NOT NULL, note TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS events (at REAL NOT NULL, proposal_id TEXT, event TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


class Store:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        conn.row_factory = sqlite3.Row
        conn.executescript(SCHEMA)

    def _rows(self, sql: str, args: tuple = ()) -> list[dict]:
        return [dict(row, evidence=json.loads(row["evidence"])) for row in self.conn.execute(sql, args)]

    def log(self, event: str, proposal_id: str | None = None, detail: str = "") -> None:
        with self.conn:
            self.conn.execute("INSERT INTO events VALUES (?, ?, ?, ?)", (time.time(), proposal_id, event, detail))

    def add_candidates(self, proposals: list[dict]) -> int:
        now = time.time()
        with self.conn:
            for p in proposals:
                self.conn.execute(
                    "INSERT INTO proposals (id, text, target, status, evidence, days, created_at, changed_at) "
                    "VALUES (?, ?, ?, 'queued', ?, ?, ?, ?)",
                    (uuid.uuid4().hex[:8], p["text"], p["target"], json.dumps(p["evidence"]), p["days"], now, now))
        return len(proposals)

    def release(self, night: str, cap: int) -> list[dict]:
        """Show up to ``cap`` proposals for this night, strongest first; the rest keep waiting."""
        shown = self.conn.execute("SELECT COUNT(*) FROM proposals WHERE shown_night = ?", (night,)).fetchone()[0]
        chosen = self._rows("SELECT * FROM proposals WHERE status = 'queued' ORDER BY days DESC, created_at, rowid LIMIT ?",
                            (max(cap - shown, 0),))
        with self.conn:
            for p in chosen:
                self.conn.execute("UPDATE proposals SET status = 'pending', shown_night = ?, changed_at = ? WHERE id = ?",
                                  (night, time.time(), p["id"]))
        return [dict(p, status="pending", shown_night=night) for p in chosen]

    def get(self, proposal_id: str) -> dict | None:
        rows = self._rows("SELECT * FROM proposals WHERE id = ?", (proposal_id,))
        return rows[0] if rows else None

    def by_status(self, *statuses: str) -> list[dict]:
        marks = ",".join("?" * len(statuses))
        return self._rows(f"SELECT * FROM proposals WHERE status IN ({marks}) ORDER BY changed_at DESC, rowid", statuses)

    def set_status(self, proposal_id: str, status: str, note: str = "") -> None:
        if status not in STATUSES:
            raise ValueError(f"unknown status {status!r}")
        with self.conn:
            self.conn.execute("UPDATE proposals SET status = ?, note = ?, changed_at = ? WHERE id = ?",
                              (status, note, time.time(), proposal_id))
        self.log(status, proposal_id, note)

    def claim(self, proposal_id: str, allowed: tuple[str, ...], status: str, note: str = "") -> bool:
        """Move a proposal to ``status`` only if it is in one of ``allowed`` right now. One caller wins."""
        marks = ",".join("?" * len(allowed))
        with self.conn:
            changed = self.conn.execute(
                f"UPDATE proposals SET status = ?, note = ?, changed_at = ? WHERE id = ? AND status IN ({marks})",
                (status, note, time.time(), proposal_id, *allowed)).rowcount
        if changed:
            self.log(status, proposal_id, note)
        return bool(changed)

    def begin_run(self, now: float, stale_before: float) -> bool:
        """Take the "a pass is running" flag unless a pass that started after ``stale_before`` holds it. One caller wins."""
        with self.conn:
            self.conn.execute("INSERT OR IGNORE INTO kv VALUES ('running_since', '')")
            return bool(self.conn.execute(
                "UPDATE kv SET value = ? WHERE key = 'running_since' AND (value = '' OR CAST(value AS REAL) < ?)",
                (str(now), stale_before)).rowcount)

    def end_run(self, now: float) -> None:
        """Give the flag back, but only if it is still this pass's own: a pass that outlived the stale limit
        must not clear the flag of the pass that took over from it."""
        with self.conn:
            self.conn.execute("UPDATE kv SET value = '' WHERE key = 'running_since' AND value = ?", (str(now),))

    def known_texts(self) -> list[str]:
        """Every fact ever proposed, whatever became of it, so a skipped one is not proposed again."""
        return [row[0] for row in self.conn.execute("SELECT text FROM proposals")]

    def get_value(self, key: str, default: str = "") -> str:
        row = self.conn.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default

    def set_value(self, key: str, value: str) -> None:
        with self.conn:
            self.conn.execute("INSERT INTO kv VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))
