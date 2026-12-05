"""Local SQLite History Store (`~/.prose_humanizer/history.db`, pure stdlib, WAL mode).

Provides thread-safe, searchable, pinnable persistence for Humanizer Studio, Detector,
Grammar, Similarity, and CLI sessions without storing any API keys.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import threading
from typing import Any
import uuid


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS history_entries (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    title TEXT NOT NULL,
    tool TEXT NOT NULL,
    input_text TEXT NOT NULL,
    output_text TEXT NOT NULL,
    metadata_json TEXT NOT NULL,
    pinned INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_history_tool_created ON history_entries (tool, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_history_pinned_created ON history_entries (pinned DESC, created_at DESC);
"""


def _sanitize_metadata(meta: dict[str, Any] | None) -> dict[str, Any]:
    """Defensively strip any sensitive API key fields before persisting metadata."""
    if not isinstance(meta, dict):
        return {}
    clean: dict[str, Any] = {}
    for k, v in meta.items():
        if "api_key" in str(k).lower() or "secret" in str(k).lower() or "token" == str(k).lower():
            continue
        if isinstance(v, dict):
            clean[k] = _sanitize_metadata(v)
        else:
            clean[k] = v
    return clean


class HistoryStore:
    """Thread-safe SQLite WAL-mode history store for local academic humanizer runs."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        if db_path is None:
            env_path = os.environ.get("PROSE_HUMANIZER_DB_PATH", "").strip()
            resolved = Path(env_path).expanduser() if env_path else (Path.home() / ".prose_humanizer" / "history.db")
        else:
            resolved = Path(db_path).expanduser()
        resolved.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = resolved
        self._lock = threading.RLock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_db(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.executescript(_SCHEMA_SQL)
                conn.commit()
            finally:
                conn.close()

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        try:
            metadata = json.loads(row["metadata_json"]) if row["metadata_json"] else {}
        except json.JSONDecodeError:
            metadata = {}
        return {
            "id": row["id"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "title": row["title"],
            "tool": row["tool"],
            "input_text": row["input_text"],
            "output_text": row["output_text"],
            "metadata": metadata,
            "pinned": bool(row["pinned"]),
        }

    def save_entry(
        self,
        title: str,
        tool: str,
        input_text: str,
        output_text: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Insert a new history record and return its canonical dictionary representation."""
        entry_id = uuid.uuid4().hex[:16]
        now = datetime.now(timezone.utc).isoformat()
        clean_title = (title or "").strip() or f"{tool.capitalize()} ({now[:10]})"
        safe_meta = _sanitize_metadata(metadata)
        meta_json = json.dumps(safe_meta, ensure_ascii=False)

        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO history_entries
                        (id, created_at, updated_at, title, tool, input_text, output_text, metadata_json, pinned)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
                    """,
                    (entry_id, now, now, clean_title, str(tool), str(input_text), str(output_text), meta_json),
                )
                conn.commit()
                row = conn.execute(
                    "SELECT * FROM history_entries WHERE id = ?",
                    (entry_id,),
                ).fetchone()
            finally:
                conn.close()
        assert row is not None
        return self._row_to_dict(row)

    def list_entries(
        self,
        query: str = "",
        tool: str | None = None,
        pinned_only: bool = False,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """List history entries filtered by optional search query, tool name, and pin status."""
        clauses: list[str] = []
        params: list[Any] = []

        if query and query.strip():
            like = f"%{query.strip()}%"
            clauses.append("(title LIKE ? OR input_text LIKE ? OR output_text LIKE ?)")
            params.extend([like, like, like])
        if tool and tool.strip():
            clauses.append("tool = ?")
            params.append(tool.strip())
        if pinned_only:
            clauses.append("pinned = 1")

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        lim = max(1, min(500, int(limit)))
        sql = (
            f"SELECT * FROM history_entries {where_sql} "
            "ORDER BY pinned DESC, created_at DESC LIMIT ?"
        )
        params.append(lim)

        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(sql, params).fetchall()
            finally:
                conn.close()
        return [self._row_to_dict(r) for r in rows]

    def get_entry(self, entry_id: str) -> dict[str, Any] | None:
        """Retrieve one history entry by ID, or None if not found."""
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT * FROM history_entries WHERE id = ?",
                    (str(entry_id),),
                ).fetchone()
            finally:
                conn.close()
        return self._row_to_dict(row) if row is not None else None

    def set_pinned(self, entry_id: str, pinned: bool) -> bool:
        """Pin or unpin an entry. Returns True if the entry existed and was updated."""
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.execute(
                    "UPDATE history_entries SET pinned = ?, updated_at = ? WHERE id = ?",
                    (1 if pinned else 0, now, str(entry_id)),
                )
                conn.commit()
                return cur.rowcount > 0
            finally:
                conn.close()

    def delete_entry(self, entry_id: str) -> bool:
        """Delete an entry by ID. Returns True if a row was deleted."""
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.execute(
                    "DELETE FROM history_entries WHERE id = ?",
                    (str(entry_id),),
                )
                conn.commit()
                return cur.rowcount > 0
            finally:
                conn.close()


__all__ = ["HistoryStore"]
