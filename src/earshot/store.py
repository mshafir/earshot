"""SQLite store: every mention found, its score, draft, clip and what you did with it."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from earshot.models import Mention

SCHEMA = """
CREATE TABLE IF NOT EXISTS mentions (
  profile TEXT NOT NULL, id TEXT NOT NULL,
  source TEXT, query TEXT, community TEXT, author TEXT, title TEXT, text TEXT, url TEXT, context TEXT,
  created_at TEXT, points INTEGER, found_at TEXT,
  status TEXT NOT NULL,              -- scoring | filtered | low | drafting | ready | posted | skipped | error
  score INTEGER, intent TEXT, score_reason TEXT, angle TEXT,
  draft TEXT, draft_json TEXT, error TEXT,
  clip_request TEXT, clip_status TEXT, clip_path TEXT, clip_error TEXT,
  posted_text TEXT, decided_at TEXT, notified INTEGER DEFAULT 0,
  PRIMARY KEY (profile, id)
);
CREATE INDEX IF NOT EXISTS mentions_status ON mentions(profile, status);
CREATE TABLE IF NOT EXISTS source_state (
  profile TEXT, source TEXT, last_run TEXT, last_error TEXT, PRIMARY KEY (profile, source)
);
"""

FIELDS = ["profile", "id", "source", "query", "community", "author", "title", "text", "url", "context", "created_at",
          "points", "found_at", "status", "score", "intent", "score_reason", "angle", "draft", "draft_json", "error",
          "clip_request", "clip_status", "clip_path", "clip_error", "posted_text", "decided_at", "notified"]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.db.executescript(SCHEMA)

    # -- writes ---------------------------------------------------------------
    def add(self, profile: str, m: Mention, status: str) -> bool:
        """Insert a new mention. Returns False if it was already known."""
        with self.lock, self.db:
            cur = self.db.execute(
                "INSERT OR IGNORE INTO mentions (profile,id,source,query,community,author,title,text,url,context,"
                "created_at,points,found_at,status) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (profile, m.id, m.source, m.query, m.community, m.author, m.title, m.text, m.url, m.context,
                 m.created_at.isoformat(), m.points, now(), status))
            return cur.rowcount > 0

    def update(self, profile: str, id: str, **fields) -> None:
        bad = set(fields) - set(FIELDS)
        if bad:
            raise ValueError(f"unknown fields {bad}")
        if not fields:
            return
        sets = ",".join(f"{k}=?" for k in fields)
        with self.lock, self.db:
            self.db.execute(f"UPDATE mentions SET {sets} WHERE profile=? AND id=?", (*fields.values(), profile, id))

    def ran(self, profile: str, source: str, error: str | None = None) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT INTO source_state (profile,source,last_run,last_error) VALUES (?,?,?,?) "
                            "ON CONFLICT(profile,source) DO UPDATE SET last_run=excluded.last_run, last_error=excluded.last_error",
                            (profile, source, now(), error))

    # -- reads ----------------------------------------------------------------
    def get(self, profile: str, id: str) -> dict | None:
        with self.lock:
            row = self.db.execute("SELECT * FROM mentions WHERE profile=? AND id=?", (profile, id)).fetchone()
        return dict(row) if row else None

    def list(self, profile: str | None = None, statuses: list[str] | None = None, limit: int = 200) -> list[dict]:
        q, args = "SELECT * FROM mentions WHERE 1=1", []
        if profile:
            q += " AND profile=?"; args.append(profile)
        if statuses:
            q += f" AND status IN ({','.join('?' * len(statuses))})"; args += statuses
        q += " ORDER BY COALESCE(score,0) DESC, found_at DESC LIMIT ?"; args.append(limit)
        with self.lock:
            return [dict(r) for r in self.db.execute(q, args).fetchall()]

    def clip_queue(self) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.db.execute("SELECT * FROM mentions WHERE clip_status='queued' ORDER BY decided_at").fetchall()]

    def with_status(self, status: str, profile: str | None = None) -> list[dict]:
        return self.list(profile, [status], limit=1000)

    def last_run(self, profile: str, source: str) -> datetime | None:
        with self.lock:
            row = self.db.execute("SELECT last_run FROM source_state WHERE profile=? AND source=?", (profile, source)).fetchone()
        return datetime.fromisoformat(row[0]) if row and row[0] else None

    def source_states(self) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.db.execute("SELECT * FROM source_state ORDER BY profile, source").fetchall()]

    def decisions(self, profile: str, limit: int = 20) -> list[dict]:
        """Your latest Posted / Skipped calls, newest first: the examples the prompts learn from."""
        with self.lock:
            rows = self.db.execute(
                "SELECT * FROM mentions WHERE profile=? AND status IN ('posted','skipped') AND decided_at IS NOT NULL "
                "ORDER BY decided_at DESC LIMIT ?", (profile, limit)).fetchall()
        return [dict(r) for r in rows]

    def counts(self, profile: str | None = None) -> dict[str, int]:
        q, args = "SELECT status, COUNT(*) FROM mentions", []
        if profile:
            q += " WHERE profile=?"; args.append(profile)
        with self.lock:
            return {s: n for s, n in self.db.execute(q + " GROUP BY status", args).fetchall()}


def loads(value: str | None):
    try:
        return json.loads(value) if value else None
    except json.JSONDecodeError:
        return None
