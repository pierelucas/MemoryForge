from __future__ import annotations

import math
import os
import re
import sqlite3
import struct
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY,
    uuid TEXT NOT NULL UNIQUE,
    scope TEXT NOT NULL,
    text TEXT NOT NULL,
    embedding BLOB,
    kind TEXT NOT NULL DEFAULT 'fact',
    source TEXT,
    confidence REAL NOT NULL DEFAULT 1,
    pinned INTEGER NOT NULL DEFAULT 0,
    forgotten INTEGER NOT NULL DEFAULT 0,
    superseded_by TEXT,
    tier TEXT NOT NULL DEFAULT 'durable',
    recalls INTEGER NOT NULL DEFAULT 0,
    last_recalled_at TEXT,
    importance INTEGER NOT NULL DEFAULT 5,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_memories_scope ON memories(scope);
CREATE INDEX IF NOT EXISTS idx_live_scope ON memories(scope)
    WHERE forgotten=0 AND superseded_by IS NULL;
CREATE INDEX IF NOT EXISTS idx_memories_active ON memories(forgotten, superseded_by);

CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
    text, scope, kind,
    content='memories',
    content_rowid='id',
    tokenize='unicode61'
);

CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
    INSERT INTO memories_fts(rowid, text, scope, kind)
    VALUES (new.id, new.text, new.scope, new.kind);
END;

CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, text, scope, kind)
    VALUES ('delete', old.id, old.text, old.scope, old.kind);
END;

CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, text, scope, kind)
    VALUES ('delete', old.id, old.text, old.scope, old.kind);
    INSERT INTO memories_fts(rowid, text, scope, kind)
    VALUES (new.id, new.text, new.scope, new.kind);
END;

CREATE TABLE IF NOT EXISTS dreams (
    id INTEGER PRIMARY KEY,
    uuid TEXT NOT NULL UNIQUE,
    scope TEXT NOT NULL,
    phase TEXT NOT NULL,
    summary TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_dreams_scope ON dreams(scope, created_at);

CREATE TABLE IF NOT EXISTS personas (
    id INTEGER PRIMARY KEY,
    uuid TEXT NOT NULL UNIQUE,
    scope TEXT NOT NULL,
    slot TEXT NOT NULL,
    text TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(scope, slot)
);
"""


# Execute individually inside one transaction. executescript commits pending work.
_PROJECT_DDL = (
    """CREATE TABLE projects (
        id TEXT PRIMARY KEY NOT NULL,
        name TEXT NOT NULL CHECK(length(trim(name)) > 0),
        created_at TEXT NOT NULL,
        archived_at TEXT
    )""",
    """CREATE TABLE project_roots (
        canonical_path TEXT PRIMARY KEY NOT NULL,
        project_id TEXT NOT NULL REFERENCES projects(id)
    )""",
    """CREATE TABLE repo_bindings (
        repo_scope TEXT PRIMARY KEY NOT NULL,
        project_id TEXT NOT NULL REFERENCES projects(id)
    )""",
    """CREATE TABLE local_repos (
        common_git_dir TEXT PRIMARY KEY NOT NULL,
        id TEXT NOT NULL UNIQUE,
        confirmed_scope TEXT NOT NULL
    )""",
    "CREATE INDEX project_roots_by_project ON project_roots(project_id)",
    "CREATE INDEX repo_bindings_by_project ON repo_bindings(project_id)",
)


_SKILL_DDL = (
    """CREATE TABLE skills(
        id TEXT PRIMARY KEY NOT NULL, scope TEXT NOT NULL, slug TEXT NOT NULL,
        active_version INTEGER, disabled_at TEXT, revision INTEGER NOT NULL DEFAULT 0,
        UNIQUE(scope,slug), UNIQUE(scope,id),
        FOREIGN KEY(id,active_version) REFERENCES skill_versions(skill_id,version) DEFERRABLE INITIALLY DEFERRED
    )""",
    """CREATE TABLE skill_versions(
        skill_id TEXT NOT NULL, version INTEGER NOT NULL, scope TEXT NOT NULL, base_version INTEGER,
        status TEXT NOT NULL CHECK(status IN ('draft','active','retired','rejected','invalid')),
        title TEXT NOT NULL, description TEXT NOT NULL, triggers TEXT NOT NULL, prerequisites TEXT NOT NULL,
        steps TEXT NOT NULL, checks TEXT NOT NULL, pitfalls TEXT NOT NULL, content_hash TEXT NOT NULL,
        created_at TEXT NOT NULL, copied_from INTEGER,
        PRIMARY KEY(skill_id,version), UNIQUE(scope,skill_id,version),
        FOREIGN KEY(scope,skill_id) REFERENCES skills(scope,id) ON DELETE CASCADE
    )""",
    "CREATE UNIQUE INDEX one_active_skill ON skill_versions(skill_id) WHERE status='active'",
    """CREATE TRIGGER immutable_skill BEFORE UPDATE OF skill_id,version,scope,base_version,title,description,
       triggers,prerequisites,steps,checks,pitfalls,content_hash,created_at,copied_from ON skill_versions
       BEGIN SELECT RAISE(ABORT,'immutable version'); END""",
    """CREATE TABLE skill_events(
        scope TEXT NOT NULL, event_id TEXT NOT NULL, session_id TEXT NOT NULL, task_key TEXT NOT NULL,
        outcome TEXT NOT NULL, sanitized_summary TEXT NOT NULL, skill_id TEXT, version INTEGER, created_at TEXT NOT NULL,
        CHECK((skill_id IS NULL) = (version IS NULL)), PRIMARY KEY(scope,event_id),
        FOREIGN KEY(scope,skill_id,version) REFERENCES skill_versions(scope,skill_id,version) ON DELETE CASCADE
    )""",
    "CREATE INDEX skill_event_group ON skill_events(scope,task_key,created_at)",
    """CREATE TABLE skill_evidence(
        scope TEXT NOT NULL, skill_id TEXT NOT NULL, version INTEGER NOT NULL, event_id TEXT NOT NULL,
        PRIMARY KEY(skill_id,version,event_id),
        FOREIGN KEY(scope,skill_id,version) REFERENCES skill_versions(scope,skill_id,version) ON DELETE CASCADE,
        FOREIGN KEY(scope,event_id) REFERENCES skill_events(scope,event_id) ON DELETE CASCADE
    )""",
    """CREATE TABLE skill_decisions(
        skill_id TEXT NOT NULL, version INTEGER NOT NULL, action TEXT NOT NULL,
        actor TEXT NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL,
        FOREIGN KEY(skill_id,version) REFERENCES skill_versions(skill_id,version) ON DELETE CASCADE
    )""",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def pack_vec(values: list[float]) -> bytes:
    return struct.pack(f"{len(values)}f", *values)


def unpack_vec(blob: bytes | None) -> list[float] | None:
    if not blob:
        return None
    count = len(blob) // 4
    if count == 0:
        return None
    return list(struct.unpack(f"{count}f", blob[: count * 4]))


def cosine(left: list[float], right: list[float]) -> float:
    if len(left) != len(right) or not left:
        return 0.0
    if hasattr(math, "sumprod"):
        # Python 3.12+ accumulates products in C, avoiding a Python loop per candidate.
        norm = math.sqrt(math.sumprod(left,left) * math.sumprod(right,right))
        return math.sumprod(left,right) / norm if norm else 0.0
    dot = 0.0
    left_norm = 0.0
    right_norm = 0.0
    for a, b in zip(left, right, strict=True):
        dot += a * b
        left_norm += a * a
        right_norm += b * b
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot / math.sqrt(left_norm * right_norm)


def clamp_limit(limit: int, maximum: int = 200) -> int:
    try:
        value = int(limit)
    except (TypeError, ValueError):
        return 50
    return max(1, min(value, maximum))


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = path
        self._lock = threading.Lock()
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA busy_timeout=5000")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.executescript(SCHEMA)
        self.conn.commit()
        self._migrate_columns()
        try:
            # SQLite creates the file with the process umask. Memory may
            # contain personal facts, so keep it private like the config.
            os.chmod(path, 0o600)
        except OSError:
            pass
        try:
            self._migrate_projects()
            with self.registry_transaction(write=True) as conn:
                if not conn.execute("SELECT 1 FROM schema_migrations WHERE name='skills_v1'").fetchone():
                    for statement in _SKILL_DDL:
                        conn.execute(statement)
                    conn.execute("INSERT INTO schema_migrations VALUES('skills_v1')")
                conn.execute("""CREATE TABLE IF NOT EXISTS skill_modes(
                    scope TEXT PRIMARY KEY, mode TEXT NOT NULL CHECK(mode IN ('off','review','auto')))""")
                if not conn.execute("SELECT 1 FROM schema_migrations WHERE name='autonomous_skills_v1'").fetchone():
                    conn.execute("ALTER TABLE skill_modes RENAME TO old_skill_modes")
                    conn.execute("""CREATE TABLE skill_modes(
                        scope TEXT PRIMARY KEY, mode TEXT NOT NULL CHECK(mode IN ('off','review','auto','autonomous')))""")
                    conn.execute("INSERT INTO skill_modes SELECT scope,mode FROM old_skill_modes")
                    conn.execute("DROP TABLE old_skill_modes")
                    conn.execute("INSERT INTO schema_migrations VALUES('autonomous_skills_v1')")
                conn.execute("""CREATE TABLE IF NOT EXISTS skill_jobs(
                    scope TEXT NOT NULL, task_key TEXT NOT NULL, token TEXT, lease_until TEXT,
                    paused INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(scope,task_key))""")
                conn.execute("CREATE INDEX IF NOT EXISTS feedback ON skill_events(skill_id,version)")
            self._migrate_scopes()
        except Exception:
            self.conn.close()
            raise

    def close(self) -> None:
        with self._lock:
            self.conn.close()

    def __del__(self) -> None:
        # A replaced service is not closed eagerly (see get_service); close
        # its connection when it is collected instead of leaking it.
        conn = getattr(self, "conn", None)
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001 — interpreter shutdown
                pass

    def insert(
        self,
        *,
        text: str,
        scope: str,
        kind: str,
        source: str | None,
        embedding: list[float] | None,
        confidence: float = 1.0,
        pinned: bool = False,
        tier: str = "durable",
        importance: int | None = None,
    ) -> dict:
        now = utc_now()
        memory_id = uuid.uuid4().hex
        stored_tier = tier if tier in {"daily", "durable"} else "durable"
        stored_importance = importance if importance is not None else _importance_for(kind)
        with self._lock:
            cur = self.conn.execute(
                """
                INSERT INTO memories (
                    uuid, scope, text, embedding, kind, source, confidence,
                    pinned, forgotten, superseded_by, tier, recalls, last_recalled_at,
                    importance, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, ?, 0, NULL, ?, ?, ?)
                """,
                (
                    memory_id,
                    scope,
                    text,
                    pack_vec(embedding) if embedding else None,
                    kind,
                    source,
                    confidence,
                    1 if pinned else 0,
                    stored_tier,
                    max(1, min(10, int(stored_importance))),
                    now,
                    now,
                ),
            )
            self.conn.commit()
            row_id = cur.lastrowid
        return self._by_rowid(row_id)

    def _by_rowid(self, row_id: int) -> dict:
        with self._lock:
            row = self.conn.execute("SELECT * FROM memories WHERE id = ?", (row_id,)).fetchone()
        if row is None:
            raise KeyError(row_id)
        return row_to_dict(row)

    def get(self, memory_id: str) -> dict | None:
        with self._lock:
            row = self.conn.execute("SELECT * FROM memories WHERE uuid = ?", (memory_id,)).fetchone()
        return row_to_dict(row) if row else None

    def find_exact(self, scope: str, text: str) -> dict | None:
        # SQLite's lower() only folds ASCII, which breaks German umlauts.
        needle = text.strip().casefold()
        with self._lock:
            rows = self.conn.execute(
                """
                SELECT * FROM memories
                WHERE scope = ? AND forgotten = 0 AND superseded_by IS NULL
                ORDER BY id DESC
                """,
                (scope,),
            ).fetchall()
        for row in rows:
            if row["text"].strip().casefold() == needle:
                return row_to_dict(row)
        return None

    def update_text(
        self,
        memory_id: str,
        text: str,
        embedding: list[float] | None,
        kind: str | None = None,
        scope: str | None = None,
        expected_scope: str | None = None,
    ) -> dict:
        current = self.get(memory_id)
        if current is None:
            raise KeyError(memory_id)
        with self._lock:
            result = self.conn.execute(
                """
                UPDATE memories
                SET text = ?, embedding = ?, kind = ?, scope = ?, updated_at = ?
                WHERE uuid = ? AND scope = ?
                """,
                (
                    text,
                    pack_vec(embedding) if embedding else None,
                    kind or current["kind"],
                    scope or current["scope"],
                    utc_now(),
                    memory_id,
                    expected_scope or current["scope"],
                ),
            )
            self.conn.commit()
            if not result.rowcount:
                raise KeyError(memory_id)
        found = self.get(memory_id)
        if found is None:
            raise KeyError(memory_id)
        return found

    def set_tier(self, memory_id: str, tier: str) -> None:
        if tier not in {"daily", "durable"}:
            raise ValueError(tier)
        if self.get(memory_id) is None:
            raise KeyError(memory_id)
        with self._lock:
            self.conn.execute(
                "UPDATE memories SET tier = ?, updated_at = ? WHERE uuid = ?",
                (tier, utc_now(), memory_id),
            )
            self.conn.commit()

    def note_recalls(self, ids: list[str]) -> None:
        """Count an explicit search hit. Does not touch updated_at, so decay stays honest."""
        if not ids:
            return
        now = utc_now()
        with self._lock:
            for start in range(0, len(ids), 500):
                chunk = [memory_id for memory_id in ids[start : start + 500] if memory_id]
                if not chunk:
                    continue
                marks = ",".join("?" for _ in chunk)
                self.conn.execute(
                    f"""
                    UPDATE memories
                    SET recalls = recalls + 1, last_recalled_at = ?
                    WHERE uuid IN ({marks}) AND forgotten = 0 AND superseded_by IS NULL
                    """,
                    [now, *chunk],
                )
            self.conn.commit()

    def set_kind(self, memory_id: str, kind: str) -> None:
        with self._lock:
            self.conn.execute(
                "UPDATE memories SET kind = ? WHERE uuid = ?",
                (kind, memory_id),
            )
            self.conn.commit()

    def set_embedding(self, memory_id: str, embedding: list[float]) -> None:
        with self._lock:
            self.conn.execute(
                "UPDATE memories SET embedding = ? WHERE uuid = ?",
                (pack_vec(embedding), memory_id),
            )
            self.conn.commit()

    def set_pinned(self, memory_id: str, pinned: bool, scope=None) -> dict:
        if self.get(memory_id) is None:
            raise KeyError(memory_id)
        with self._lock:
            result = self.conn.execute(
                "UPDATE memories SET pinned = ?, updated_at = ? WHERE uuid = ? AND (? IS NULL OR scope=?)",
                (1 if pinned else 0, utc_now(), memory_id, scope, scope),
            )
            self.conn.commit()
            if not result.rowcount:
                raise KeyError(memory_id)
        found = self.get(memory_id)
        if found is None:
            raise KeyError(memory_id)
        return found

    def forget(self, memory_id: str, scope=None) -> None:
        if self.get(memory_id) is None:
            raise KeyError(memory_id)
        with self._lock:
            result = self.conn.execute(
                "UPDATE memories SET forgotten = 1, pinned = 0, updated_at = ? WHERE uuid = ? AND (? IS NULL OR scope=?)",
                (utc_now(), memory_id, scope, scope),
            )
            self.conn.commit()
            if not result.rowcount:
                raise KeyError(memory_id)

    def scope_counts(self, scope: str) -> dict[str, int]:
        """Every stored row for a scope, including forgotten and replaced memories."""
        with self._lock:
            return self.count_rows(self.conn, scope)

    @staticmethod
    def count_rows(conn: sqlite3.Connection, scope: str) -> dict[str, int]:
        return {
            table: conn.execute(f"SELECT COUNT(*) FROM {table} WHERE scope = ?", (scope,)).fetchone()[0]
            for table in ("memories", "dreams", "personas")
        }

    @contextmanager
    def registry_transaction(self, *, write: bool = False):
        """Read a consistent binding snapshot or recheck and commit a change atomically."""
        with self._lock, self.conn:
            self.conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield self.conn

    def skill_scopes(self):
        with self._lock:
            return [r[0] for r in self.conn.execute(
                "SELECT scope FROM skills UNION SELECT scope FROM skill_events UNION SELECT scope FROM skill_modes"
            )]

    def purge_scope(self, scope: str) -> dict[str, int]:
        """Delete every row for a scope. Returns how many rows were removed.

        secure_delete overwrites the pages. A checkpoint writes those zeros
        back over the old database pages, then VACUUM rewrites the file so the
        deleted text is not left in free pages or the WAL.
        """
        with self._lock:
            previous = self.conn.execute("PRAGMA secure_delete").fetchone()
            secure = int(previous[0]) if previous else 0
            self.conn.execute("PRAGMA secure_delete = ON")
            try:
                memories = self.conn.execute(
                    "DELETE FROM memories WHERE scope = ?",
                    (scope,),
                ).rowcount
                dreams = self.conn.execute(
                    "DELETE FROM dreams WHERE scope = ?",
                    (scope,),
                ).rowcount
                personas = self.conn.execute(
                    "DELETE FROM personas WHERE scope = ?",
                    (scope,),
                ).rowcount
                for table in ("skill_jobs","skill_modes","skill_events","skills"):
                    self.conn.execute(f"DELETE FROM {table} WHERE scope=?", (scope,))
                if scope.startswith("workspace:"):
                    project_id = scope[10:]
                    self.conn.execute("""DELETE FROM pending_paths WHERE kind='root' AND path IN
                        (SELECT canonical_path FROM project_roots WHERE project_id=?)""",(project_id,))
                    for table in ("project_roots","repo_bindings"):
                        self.conn.execute(f"DELETE FROM {table} WHERE project_id=?", (project_id,))
                    self.conn.execute("DELETE FROM projects WHERE id=?",(project_id,))
                else:
                    self.conn.execute("DELETE FROM repo_bindings WHERE repo_scope=?",(scope,))
                # Drop the deleted rows' tokens from the full-text index too.
                self.conn.execute("INSERT INTO memories_fts(memories_fts) VALUES ('optimize')")
                self.conn.commit()
                # Always rewrite. A retry after a failed VACUUM may delete
                # zero rows and would otherwise leave the old pages on disk.
                # FULL copies the zeroed pages onto the main file before
                # VACUUM unlinks it. TRUNCATE then drops the WAL tail.
                self.conn.execute("PRAGMA wal_checkpoint(FULL)")
                self.conn.commit()
                self.conn.execute("VACUUM")
                self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except sqlite3.Error:
                self.conn.rollback()
                raise
            finally:
                if secure == 1:
                    self.conn.execute("PRAGMA secure_delete = ON")
                elif secure == 2:
                    self.conn.execute("PRAGMA secure_delete = FAST")
                else:
                    self.conn.execute("PRAGMA secure_delete = OFF")
        return {
            "memories": int(memories),
            "dreams": int(dreams),
            "personas": int(personas),
        }

    def supersede(self, old_ids: list[str], new_id: str, *, scope: str | None = None) -> int:
        """Mark old rows as replaced. Returns how many rows actually changed.

        With a scope, ids from another scope are left alone so one repository
        can never retire a fact that belongs somewhere else.
        """
        now = utc_now()
        updated = 0
        with self._lock:
            for old_id in old_ids:
                if not isinstance(old_id, str) or not old_id or old_id == new_id:
                    continue
                sql = """
                    UPDATE memories
                    SET superseded_by = ?, pinned = 0, updated_at = ?
                    WHERE uuid = ? AND uuid != ?
                      AND forgotten = 0 AND superseded_by IS NULL
                """
                params: list = [new_id, now, old_id, new_id]
                if scope:
                    sql += " AND scope = ?"
                    params.append(scope)
                updated += self.conn.execute(sql, params).rowcount
            self.conn.commit()
        return updated

    def list_memories(
        self,
        *,
        scope: str | None = None,
        include_global: bool = False,
        limit: int = 50,
        pinned_only: bool = False,
        tier: str | None = None,
        kind: str | None = None,
    ) -> list[dict]:
        where, params = _active_scope(scope, include_global)
        if pinned_only:
            where += " AND pinned = 1"
        if tier in {"daily", "durable"}:
            where += " AND tier = ?"
            params.append(tier)
        if kind:
            where += " AND kind = ?"
            params.append(kind)
        params.append(clamp_limit(limit))
        with self._lock:
            rows = self.conn.execute(
                f"""
                SELECT * FROM memories
                WHERE {where}
                ORDER BY pinned DESC, updated_at DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
        return [row_to_dict(row) for row in rows]

    def all_active(self, scope: str | None = None) -> list[dict]:
        """Every active row in a scope, for dream and reembed. No page limit."""
        where, params = _active_scope(scope, include_global=False)
        with self._lock:
            rows = self.conn.execute(
                f"SELECT * FROM memories WHERE {where} ORDER BY id",
                params,
            ).fetchall()
        return [row_to_dict(row) for row in rows]

    def scopes(self) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                """
                SELECT scope, COUNT(*) AS n
                FROM memories
                WHERE forgotten = 0 AND superseded_by IS NULL
                GROUP BY scope
                ORDER BY CASE WHEN scope = 'global' THEN 0 ELSE 1 END, scope
                """
            ).fetchall()
        return [{"scope": row["scope"], "count": row["n"]} for row in rows]

    def tier_counts(self, scope: str | None = None) -> dict[str, int]:
        where, params = _active_scope(scope, include_global=False)
        with self._lock:
            rows = self.conn.execute(
                f"SELECT tier, COUNT(*) AS n FROM memories WHERE {where} GROUP BY tier",
                params,
            ).fetchall()
        counts = {"durable": 0, "daily": 0}
        for row in rows:
            counts[str(row["tier"])] = int(row["n"])
        return counts

    def list_recent_daily(
        self,
        *,
        scope: str | None,
        include_global: bool,
        since: str,
        limit: int = 8,
    ) -> list[dict]:
        where, params = _active_scope(scope, include_global)
        where += " AND tier = 'daily' AND created_at >= ?"
        params.extend([since, clamp_limit(limit)])
        with self._lock:
            rows = self.conn.execute(
                f"""
                SELECT * FROM memories
                WHERE {where}
                ORDER BY created_at DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
        return [row_to_dict(row) for row in rows]

    def insert_dream(self, scope: str, phase: str, summary: str) -> dict:
        now = utc_now()
        dream_id = uuid.uuid4().hex
        with self._lock:
            self.conn.execute(
                """
                INSERT INTO dreams (uuid, scope, phase, summary, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (dream_id, scope, phase, summary, now),
            )
            self.conn.commit()
            row = self.conn.execute("SELECT * FROM dreams WHERE uuid = ?", (dream_id,)).fetchone()
        return _dream_to_dict(row)

    def list_dreams(self, scope: str | None = None, limit: int = 40) -> list[dict]:
        params: list = []
        where = "1 = 1"
        if scope and scope not in {"", "all"}:
            where = "scope = ?"
            params.append(scope)
        params.append(clamp_limit(limit, 200))
        with self._lock:
            rows = self.conn.execute(
                f"SELECT * FROM dreams WHERE {where} ORDER BY created_at DESC, id DESC LIMIT ?",
                params,
            ).fetchall()
        return [_dream_to_dict(row) for row in rows]

    def get_persona(self, scope: str, slot: str) -> dict | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM personas WHERE scope = ? AND slot = ?",
                (scope, slot),
            ).fetchone()
        return _persona_to_dict(row) if row else None

    def set_persona(self, scope: str, slot: str, text: str) -> dict:
        now = utc_now()
        persona_id = uuid.uuid4().hex
        with self._lock:
            self.conn.execute(
                """
                INSERT INTO personas (uuid, scope, slot, text, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(scope, slot) DO UPDATE SET
                    text = excluded.text,
                    updated_at = excluded.updated_at
                """,
                (persona_id, scope, slot, text, now),
            )
            self.conn.commit()
            row = self.conn.execute(
                "SELECT * FROM personas WHERE scope = ? AND slot = ?",
                (scope, slot),
            ).fetchone()
        return _persona_to_dict(row)

    def delete_persona(self, scope: str, slot: str) -> None:
        with self._lock:
            self.conn.execute(
                "DELETE FROM personas WHERE scope = ? AND slot = ?",
                (scope, slot),
            )
            self.conn.commit()

    def personas_in(self, scopes: list[str]) -> dict[str, dict[str, str]]:
        found = {scope: {"identity": "", "soul": ""} for scope in scopes if scope}
        if not found:
            return {}
        marks = ",".join("?" for _ in found)
        with self._lock:
            rows = self.conn.execute(
                f"SELECT scope, slot, text FROM personas WHERE scope IN ({marks})",
                list(found),
            ).fetchall()
        for row in rows:
            if row["slot"] in {"identity", "soul"}:
                found[row["scope"]][row["slot"]] = row["text"]
        return found

    def persona_scopes(self) -> list[str]:
        with self._lock:
            rows = self.conn.execute("SELECT DISTINCT scope FROM personas ORDER BY scope").fetchall()
        return [row["scope"] for row in rows]

    def dream_scopes(self) -> list[str]:
        with self._lock:
            rows = self.conn.execute("SELECT DISTINCT scope FROM dreams ORDER BY scope").fetchall()
        return [row["scope"] for row in rows]

    def count_active(self) -> int:
        with self._lock:
            row = self.conn.execute(
                "SELECT COUNT(*) AS n FROM memories WHERE forgotten = 0 AND superseded_by IS NULL"
            ).fetchone()
        return int(row["n"]) if row else 0

    def all_for_reembed(self) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT uuid, text FROM memories WHERE forgotten = 0"
            ).fetchall()
        return [{"id": row["uuid"], "text": row["text"]} for row in rows]

    def vectors_for(self, scope: str | None, include_global: bool) -> list[tuple[str, list[float]]]:
        where, params = _active_scope(scope, include_global)
        with self._lock:
            # With many live rows SQLite otherwise tends to scan all active scopes.
            index = "INDEXED BY idx_live_scope" if scope else ""
            rows = self.conn.execute(
                f"SELECT uuid, embedding FROM memories {index} WHERE {where} AND embedding IS NOT NULL",
                params,
            ).fetchall()
        found: list[tuple[str, list[float]]] = []
        for row in rows:
            vec = unpack_vec(row["embedding"])
            if vec:
                found.append((row["uuid"], vec))
        return found

    def fts(self, match: str, scope: str | None, include_global: bool, limit: int = 30) -> dict[str, float]:
        where, params = _active_scope(scope, include_global, table="m")
        sql = f"""
            SELECT m.uuid AS uuid, bm25(memories_fts) AS rank
            FROM memories_fts
            JOIN memories m ON m.id = memories_fts.rowid
            WHERE memories_fts MATCH ? AND {where}
            ORDER BY rank
            LIMIT ?
        """
        try:
            with self._lock:
                rows = self.conn.execute(sql, [match, *params, clamp_limit(limit, 200)]).fetchall()
        except sqlite3.OperationalError:
            return {}
        scores: dict[str, float] = {}
        for row in rows:
            rank = float(row["rank"])
            scores[row["uuid"]] = -rank
        if not scores:
            return {}
        best = max(scores.values())
        worst = min(scores.values())
        if best == worst:
            # One hit, or every hit equally relevant. A zero span used to
            # collapse all scores to 0 and hide them from the result list.
            return {key: 1.0 for key in scores}
        span = best - worst
        return {key: (value - worst) / span for key, value in scores.items()}

    def get_many(self, ids: list[str]) -> list[dict]:
        if not ids:
            return []
        by_id: dict[str, dict] = {}
        with self._lock:
            # Chunked so a large candidate list never exceeds SQLite's
            # parameter limit.
            for start in range(0, len(ids), 500):
                chunk = ids[start : start + 500]
                marks = ",".join("?" for _ in chunk)
                rows = self.conn.execute(
                    f"SELECT * FROM memories WHERE uuid IN ({marks})",
                    chunk,
                ).fetchall()
                by_id.update({row["uuid"]: row_to_dict(row) for row in rows})
        return [by_id[memory_id] for memory_id in ids if memory_id in by_id]

    def _migrate_projects(self) -> None:
        from memoryforge.scope import normalize_scope

        with self._lock, self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            self.conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name TEXT PRIMARY KEY NOT NULL)")
            self.conn.execute(
                """CREATE TABLE IF NOT EXISTS pending_paths (
                    kind TEXT NOT NULL, path TEXT NOT NULL, PRIMARY KEY(kind, path)
                )"""
            )
            if self.conn.execute("SELECT 1 FROM schema_migrations WHERE name='project_registry_v1'").fetchone():
                return

            conflicts = []
            for table in ("memories", "dreams", "personas"):
                for row in self.conn.execute(f"SELECT id, scope FROM {table}"):
                    scope = normalize_scope(row["scope"]).casefold()
                    if scope.startswith(("workspace:", "project:local/")):
                        conflicts.append(f"{table}#{row['id']}")
            if conflicts:
                raise ValueError("Reserved project scope in legacy rows: " + ", ".join(conflicts))

            for statement in _PROJECT_DDL:
                self.conn.execute(statement)
            self.conn.execute("INSERT INTO schema_migrations(name) VALUES ('project_registry_v1')")

    def create_project(self, name: str) -> str:
        project_id = str(uuid.uuid4())
        with self._lock, self.conn:
            self.conn.execute(
                "INSERT INTO projects(id, name, created_at) VALUES (?, ?, ?)", (project_id, name, utc_now())
            )
        return project_id

    def list_projects(self, *, include_archived: bool = False) -> list[dict]:
        query = "SELECT * FROM projects"
        if not include_archived:
            query += " WHERE archived_at IS NULL"
        with self._lock:
            return [dict(row) for row in self.conn.execute(query + " ORDER BY name, id")]

    def rename_project(self, project_id: str, name: str) -> None:
        with self._lock, self.conn:
            result = self.conn.execute(
                "UPDATE projects SET name=? WHERE id=? AND archived_at IS NULL", (name, project_id)
            )
            if not result.rowcount:
                raise KeyError(project_id)

    def archive_project(self, project_id: str) -> None:
        with self._lock, self.conn:
            result = self.conn.execute(
                "UPDATE projects SET archived_at=? WHERE id=? AND archived_at IS NULL", (utc_now(), project_id)
            )
            if not result.rowcount:
                raise KeyError(project_id)

    def _migrate_columns(self) -> None:
        with self._lock:
            cols = {row["name"] for row in self.conn.execute("PRAGMA table_info(memories)")}
            statements = []
            if "tier" not in cols:
                statements.append("ALTER TABLE memories ADD COLUMN tier TEXT NOT NULL DEFAULT 'durable'")
            if "recalls" not in cols:
                statements.append("ALTER TABLE memories ADD COLUMN recalls INTEGER NOT NULL DEFAULT 0")
            if "last_recalled_at" not in cols:
                statements.append("ALTER TABLE memories ADD COLUMN last_recalled_at TEXT")
            if "importance" not in cols:
                statements.append("ALTER TABLE memories ADD COLUMN importance INTEGER NOT NULL DEFAULT 5")
            for sql in statements:
                self.conn.execute(sql)
            if statements:
                self.conn.commit()

    def _migrate_scopes(self) -> None:
        """Rewrite scopes that were stored in an older, unnormalized form.

        Older builds could keep a git URL with credentials in the scope column.
        Normalizing once removes those tokens from the database. Memories and
        dreams simply move. Personas are unique per (scope, slot), so two old
        spellings of one repo can collide. Merge rule: per slot the most
        recently updated text wins; on a tie the row already stored under the
        normalized scope wins. The losing row is deleted.
        """
        from memoryforge.scope import normalize_scope

        with self._lock:
            scopes: set[str] = set()
            for table in ("memories", "dreams", "personas"):
                scopes.update(row["scope"] for row in self.conn.execute(f"SELECT DISTINCT scope FROM {table}"))
            moves = {old: normalize_scope(old) or "global" for old in scopes}
            moves = {old: new for old, new in moves.items() if new != old}
            if not moves:
                return
            # Overwrite the old scope strings on disk too; they may hold tokens.
            previous = self.conn.execute("PRAGMA secure_delete").fetchone()[0]
            self.conn.execute("PRAGMA secure_delete = ON")
            try:
                for old, new in sorted(moves.items()):
                    self.conn.execute("UPDATE memories SET scope = ? WHERE scope = ?", (new, old))
                    self.conn.execute("UPDATE dreams SET scope = ? WHERE scope = ?", (new, old))
                    self._merge_personas(old, new)
                self.conn.commit()
            finally:
                self.conn.execute(f"PRAGMA secure_delete = {int(previous)}")

    def _merge_personas(self, old: str, new: str) -> None:
        for row in self.conn.execute(
            "SELECT id, slot, updated_at FROM personas WHERE scope = ?", (old,)
        ).fetchall():
            kept = self.conn.execute(
                "SELECT id, updated_at FROM personas WHERE scope = ? AND slot = ?", (new, row["slot"])
            ).fetchone()
            if kept is None:
                self.conn.execute("UPDATE personas SET scope = ? WHERE id = ?", (new, row["id"]))
            elif row["updated_at"] > kept["updated_at"]:
                self.conn.execute("DELETE FROM personas WHERE id = ?", (kept["id"],))
                self.conn.execute("UPDATE personas SET scope = ? WHERE id = ?", (new, row["id"]))
            else:
                self.conn.execute("DELETE FROM personas WHERE id = ?", (row["id"],))

    def stored_texts(self) -> list[dict]:
        """Every stored text, including forgotten and replaced rows, for scrub."""
        found: list[dict] = []
        with self._lock:
            for row in self.conn.execute("SELECT uuid, scope, text FROM memories ORDER BY id"):
                found.append({"table": "memories", "id": row["uuid"], "scope": row["scope"], "text": row["text"]})
            for row in self.conn.execute("SELECT uuid, scope, summary FROM dreams ORDER BY id"):
                found.append({"table": "dreams", "id": row["uuid"], "scope": row["scope"], "text": row["summary"]})
            for row in self.conn.execute("SELECT uuid, scope, slot, text FROM personas ORDER BY id"):
                found.append(
                    {"table": "personas", "id": row["uuid"], "scope": row["scope"], "slot": row["slot"], "text": row["text"]}
                )
        return found

    def rewrite_texts(self, changes: list[dict]) -> None:
        """Replace stored texts in place and leave no old copy in the file.

        updated_at stays, so recency ranking does not change. secure_delete
        zeroes the old cells; a checkpoint and VACUUM drop them from free
        pages and the WAL, as purge_scope does.
        """
        if not changes:
            return
        with self._lock:
            previous = self.conn.execute("PRAGMA secure_delete").fetchone()
            secure = int(previous[0]) if previous else 0
            self.conn.execute("PRAGMA secure_delete = ON")
            try:
                for change in changes:
                    if change["table"] == "memories":
                        self.conn.execute(
                            "UPDATE memories SET text = ?, embedding = ? WHERE uuid = ?",
                            (
                                change["text"],
                                pack_vec(change["embedding"]) if change.get("embedding") else None,
                                change["id"],
                            ),
                        )
                    elif change["table"] == "dreams":
                        self.conn.execute("UPDATE dreams SET summary = ? WHERE uuid = ?", (change["text"], change["id"]))
                    elif change["table"] == "personas":
                        self.conn.execute("UPDATE personas SET text = ? WHERE uuid = ?", (change["text"], change["id"]))
                # The full-text index keeps deleted tokens in old segments
                # until they are merged. optimize rewrites it without them.
                self.conn.execute("INSERT INTO memories_fts(memories_fts) VALUES ('optimize')")
                self.conn.commit()
                self.conn.execute("PRAGMA wal_checkpoint(FULL)")
                self.conn.commit()
                self.conn.execute("VACUUM")
                self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                mode = {1: "ON", 2: "FAST"}.get(secure, "OFF")
                self.conn.execute(f"PRAGMA secure_delete = {mode}")

    def embedding_dims(self) -> dict[int, int]:
        """How many active rows have vectors of each length. 0 means no vector."""
        counts: dict[int, int] = {}
        with self._lock:
            rows = self.conn.execute(
                "SELECT length(embedding) AS n, COUNT(*) AS c FROM memories "
                "WHERE forgotten = 0 AND superseded_by IS NULL GROUP BY length(embedding)"
            ).fetchall()
        for row in rows:
            size = int(row["n"] or 0) // 4
            counts[size] = counts.get(size, 0) + int(row["c"])
        return counts

    def backup_to(self, dest: Path) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            dest.unlink()
        handle = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(handle)
        out = sqlite3.connect(dest)
        try:
            with self._lock:
                self.conn.backup(out)
        finally:
            out.close()
            try:
                os.chmod(dest, 0o600)
            except OSError:
                pass


# Function words match almost every note in an OR query. They are dropped
# unless the query has nothing else.
_STOPWORDS = frozenset(
    """
    a an and are as at be by do does for from how i if in is it its of on or so that the this to
    was we were what when where which who why will with you your
    am auf aus bei das dass dem den der des die ein eine einen einer es für hat ich im in ist
    mit nicht oder sich sie sind und von was welche welcher welches wie wir wird zu zum zur
    """.split()
)


def fts_query(text: str) -> str | None:
    tokens = re.findall(r"\w+", text, flags=re.UNICODE)
    if not tokens:
        return None
    meaningful = [token for token in tokens if token.casefold() not in _STOPWORDS]
    tokens = meaningful or tokens
    # Search the text column only. Without the column filter a query like
    # "github" or "fact" matches the scope and kind columns of every row.
    parts = ['text : "' + token.replace('"', "") + '"' for token in tokens[:12]]
    return " OR ".join(parts)


def _active_scope(scope: str | tuple[str, ...] | None, include_global: bool, table: str = "") -> tuple[str, list]:
    prefix = f"{table}." if table else ""
    where = f"{prefix}forgotten = 0 AND {prefix}superseded_by IS NULL"
    params: list = []
    if isinstance(scope, tuple):
        where += f" AND {prefix}scope IN ({','.join('?' for _ in scope)})"
        params.extend(scope)
    elif scope and scope not in {"", "all"}:
        if include_global and scope != "global":
            where += f" AND {prefix}scope IN (?, 'global')"
            params.append(scope)
        else:
            where += f" AND {prefix}scope = ?"
            params.append(scope)
    return where, params


def row_to_dict(row: sqlite3.Row) -> dict:
    # sqlite3.Row has no key membership test; `in row` checks values.
    keys = set(row.keys())
    return {
        "id": row["uuid"],
        "scope": row["scope"],
        "text": row["text"],
        "kind": row["kind"],
        "source": row["source"],
        "confidence": row["confidence"],
        "pinned": bool(row["pinned"]),
        "forgotten": bool(row["forgotten"]),
        "superseded_by": row["superseded_by"],
        "tier": row["tier"] if "tier" in keys else "durable",
        "recalls": int(row["recalls"]) if "recalls" in keys and row["recalls"] is not None else 0,
        "last_recalled_at": row["last_recalled_at"] if "last_recalled_at" in keys else None,
        "importance": int(row["importance"]) if "importance" in keys and row["importance"] is not None else 5,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _persona_to_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["uuid"],
        "scope": row["scope"],
        "slot": row["slot"],
        "text": row["text"],
        "updated_at": row["updated_at"],
    }


def _dream_to_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["uuid"],
        "scope": row["scope"],
        "phase": row["phase"],
        "summary": row["summary"],
        "created_at": row["created_at"],
    }


def _importance_for(kind: str) -> int:
    return {"preference": 7, "decision": 7, "convention": 6, "debug": 6}.get(kind, 5)
