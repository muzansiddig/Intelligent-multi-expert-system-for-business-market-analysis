"""Persistent local SQLite memory for conversations and past market analyses."""

from __future__ import annotations

import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class LocalMemoryStore:
    """Stores user conversations, past analyses, and device-local memory in SQLite."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Yield a SQLite connection that always commits/rolls back AND closes its handle."""
        conn = sqlite3.connect(str(self.db_path), timeout=5.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    market TEXT DEFAULT '',
                    region TEXT DEFAULT '',
                    run_id TEXT DEFAULT '',
                    model TEXT DEFAULT '',
                    summary TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    msg_type TEXT DEFAULT 'chat',
                    run_id TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_messages_conv
                    ON messages(conversation_id, id);
                """
            )

    def create_conversation(
        self,
        title: str,
        *,
        market: str = "",
        region: str = "",
        run_id: str = "",
        model: str = "",
        summary: str = "",
        conv_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        cid = conv_id or uuid.uuid4().hex[:12]
        now = _utc_now()
        clean_title = (title or "محادثة جديدة").strip()[:120]
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO conversations
                    (id, title, market, region, run_id, model, summary, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (cid, clean_title, market, region, run_id, model, summary, now, now),
            )
        return self.get_conversation(cid) or {}

    def update_conversation(
        self,
        conv_id: str,
        *,
        title: Optional[str] = None,
        market: Optional[str] = None,
        region: Optional[str] = None,
        run_id: Optional[str] = None,
        model: Optional[str] = None,
        summary: Optional[str] = None,
    ) -> None:
        updates: List[str] = ["updated_at = ?"]
        params: List[Any] = [_utc_now()]
        for col, val in (
            ("title", title),
            ("market", market),
            ("region", region),
            ("run_id", run_id),
            ("model", model),
            ("summary", summary),
        ):
            if val is not None:
                updates.append(f"{col} = ?")
                params.append(val)
        params.append(conv_id)
        with self._lock, self._connect() as conn:
            conn.execute(
                f"UPDATE conversations SET {', '.join(updates)} WHERE id = ?",
                params,
            )

    def add_message(
        self,
        conv_id: str,
        role: str,
        content: str,
        *,
        msg_type: str = "chat",
        run_id: str = "",
    ) -> Dict[str, Any]:
        now = _utc_now()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO messages (conversation_id, role, content, msg_type, run_id, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (conv_id, role, content, msg_type, run_id, now),
            )
            conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (now, conv_id),
            )
            msg_id = cur.lastrowid
        return {
            "id": msg_id,
            "conversation_id": conv_id,
            "role": role,
            "content": content,
            "msg_type": msg_type,
            "run_id": run_id,
            "created_at": now,
        }

    def list_conversations(self, limit: int = 50, search: str = "") -> List[Dict[str, Any]]:
        safe_limit = min(max(int(limit), 1), 500)
        query = search.strip()
        with self._connect() as conn:
            if query:
                escaped = (
                    query.replace("\\", "\\\\")
                    .replace("%", "\\%")
                    .replace("_", "\\_")
                )
                like = f"%{escaped}%"
                rows = conn.execute(
                    """
                    SELECT c.*,
                           (SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id) AS message_count
                    FROM conversations c
                    WHERE c.title LIKE ? ESCAPE '\\'
                       OR c.market LIKE ? ESCAPE '\\'
                       OR c.summary LIKE ? ESCAPE '\\'
                    ORDER BY c.updated_at DESC
                    LIMIT ?
                    """,
                    (like, like, like, safe_limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT c.*,
                           (SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id) AS message_count
                    FROM conversations c
                    ORDER BY c.updated_at DESC
                    LIMIT ?
                    """,
                    (safe_limit,),
                ).fetchall()
        return [dict(r) for r in rows]

    def get_conversation(self, conv_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM conversations WHERE id = ?", (conv_id,)
            ).fetchone()
            if not row:
                return None
            msgs = conn.execute(
                "SELECT * FROM messages WHERE conversation_id = ? ORDER BY id ASC",
                (conv_id,),
            ).fetchall()
        data = dict(row)
        data["messages"] = [dict(m) for m in msgs]
        return data

    def delete_conversation(self, conv_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM conversations WHERE id = ?", (conv_id,))
            return cur.rowcount > 0

    def clear_all(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM messages")
            conn.execute("DELETE FROM conversations")

    def health_check(self) -> Dict[str, Any]:
        """Verify SQLite integrity, WAL mode, and stored record counts."""
        with self._lock, self._connect() as conn:
            integrity = conn.execute("PRAGMA quick_check").fetchone()[0]
            journal_mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            conv_count = conn.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
            msg_count = conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        return {
            "ok": integrity == "ok",
            "integrity": integrity,
            "journal_mode": journal_mode,
            "conversations_count": conv_count,
            "messages_count": msg_count,
            "db_size_bytes": self.db_path.stat().st_size if self.db_path.exists() else 0,
        }

    def sync_existing_output_runs(self, outputs_dir: Path) -> None:
        """Import any previously generated outputs/* folders into local memory once."""
        if not outputs_dir.exists():
            return
        with self._lock, self._connect() as conn:
            existing_runs = {
                row["run_id"]
                for row in conn.execute(
                    "SELECT run_id FROM conversations WHERE run_id != ''"
                ).fetchall()
            }

        for folder in sorted(
            (p for p in outputs_dir.iterdir() if p.is_dir()),
            key=lambda p: p.stat().st_mtime,
        ):
            if folder.name in existing_runs:
                continue
            md_files = sorted(folder.glob("*.md"))
            if not md_files:
                continue
            summary_file = folder / "00_executive_summary.md"
            preview_src = summary_file if summary_file.exists() else md_files[0]
            preview_text = preview_src.read_text(encoding="utf-8", errors="replace")
            pretty_title = folder.name.rsplit("_", 2)[0].replace("_", " ").title()
            conv = self.create_conversation(
                title=pretty_title or folder.name,
                market=pretty_title or folder.name,
                run_id=folder.name,
                summary=preview_text[:1200],
            )
            self.add_message(
                conv["id"],
                "assistant",
                preview_text[:2500],
                msg_type="analysis",
                run_id=folder.name,
            )

    def build_memory_context(
        self,
        current_conv_id: str,
        outputs_dir: Optional[Path] = None,
        max_past_convs: int = 5,
    ) -> str:
        """Build a concise local-memory context block from past transactions & current run."""
        parts: List[str] = []

        current = self.get_conversation(current_conv_id)
        if current and current.get("run_id") and outputs_dir:
            run_folder = outputs_dir / current["run_id"]
            if run_folder.exists():
                summary_file = run_folder / "00_executive_summary.md"
                if summary_file.exists():
                    parts.append(
                        "Current analysis executive summary:\n"
                        + summary_file.read_text(encoding="utf-8", errors="replace")[:3500]
                    )
                else:
                    first_md = sorted(run_folder.glob("*.md"))
                    if first_md:
                        parts.append(
                            f"Current analysis report ({first_md[0].name}):\n"
                            + first_md[0].read_text(encoding="utf-8", errors="replace")[:3500]
                        )

        past = [
            c
            for c in self.list_conversations(limit=max_past_convs + 1)
            if c["id"] != current_conv_id
        ][:max_past_convs]

        if past:
            lines = ["Previous saved analyses & conversations on this device:"]
            for idx, item in enumerate(past, start=1):
                snippet = (item.get("summary") or "").replace("\n", " ").strip()[:240]
                lines.append(
                    f"{idx}. {item['title']} (Market: {item.get('market') or item['title']}, "
                    f"Region: {item.get('region') or 'N/A'}): {snippet}"
                )
            parts.append("\n".join(lines))

        return "\n\n".join(parts)
