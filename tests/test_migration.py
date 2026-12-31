"""Old scope spellings are normalized in memories, dreams, and personas."""

from memoryforge.service import get_service

OLD = "project:user:secret@github.com/acme/demo"
OTHER_OLD = "project:git@github.com:acme/demo.git"
NEW = "project:github.com/acme/demo"


def _persona(store, scope, slot, text, updated_at):
    store.conn.execute(
        "INSERT INTO personas(uuid, scope, slot, text, updated_at) VALUES (?, ?, ?, ?, ?)",
        (f"{scope}-{slot}-{updated_at}", scope, slot, text, updated_at),
    )


def _personas(store):
    return {
        (row["scope"], row["slot"]): row["text"]
        for row in store.conn.execute("SELECT scope, slot, text FROM personas")
    }


def test_dreams_move_to_the_normalized_scope():
    store = get_service().store
    store.conn.execute(
        "INSERT INTO dreams(uuid, scope, phase, summary, created_at) VALUES ('d1', ?, 'rem', 'Review.', '2026-01-01')",
        (OLD,),
    )
    store.conn.commit()
    store._migrate_scopes()
    assert [row["scope"] for row in store.conn.execute("SELECT scope FROM dreams")] == [NEW]


def test_persona_without_collision_moves():
    store = get_service().store
    _persona(store, OLD, "soul", "Terse.", "2026-01-01T00:00:00+00:00")
    store.conn.commit()
    store._migrate_scopes()
    assert _personas(store) == {(NEW, "soul"): "Terse."}


def test_persona_collision_keeps_the_most_recent_text():
    store = get_service().store
    _persona(store, NEW, "soul", "Older, normalized.", "2026-01-01T00:00:00+00:00")
    _persona(store, OLD, "soul", "Newer, old spelling.", "2026-02-01T00:00:00+00:00")
    _persona(store, NEW, "identity", "Kept identity.", "2026-03-01T00:00:00+00:00")
    _persona(store, OTHER_OLD, "identity", "Stale identity.", "2026-01-15T00:00:00+00:00")
    store.conn.commit()
    store._migrate_scopes()
    assert _personas(store) == {(NEW, "soul"): "Newer, old spelling.", (NEW, "identity"): "Kept identity."}


def test_persona_tie_keeps_the_normalized_row():
    store = get_service().store
    _persona(store, NEW, "soul", "Normalized.", "2026-01-01T00:00:00+00:00")
    _persona(store, OLD, "soul", "Old spelling.", "2026-01-01T00:00:00+00:00")
    store.conn.commit()
    store._migrate_scopes()
    assert _personas(store) == {(NEW, "soul"): "Normalized."}


def test_no_credentials_remain_in_any_scope_column():
    store = get_service().store
    store.conn.execute(
        "INSERT INTO dreams(uuid, scope, phase, summary, created_at) VALUES ('d2', ?, 'rem', 'x', '2026-01-01')", (OLD,)
    )
    _persona(store, OLD, "identity", "Name.", "2026-01-01T00:00:00+00:00")
    store.conn.commit()
    store._migrate_scopes()
    for table in ("memories", "dreams", "personas"):
        for row in store.conn.execute(f"SELECT scope FROM {table}"):
            assert "secret" not in row["scope"]


def test_060_database_and_backup_preserve_scope_history(tmp_path):
    import json
    import sqlite3
    import zipfile
    from contextlib import closing
    from pathlib import Path

    from memoryforge.backup import create_backup
    from memoryforge.paths import db_path
    from memoryforge.service import reset

    def snapshot(conn):
        return [
            [tuple(row) for row in conn.execute(sql)]
            for sql in (
                "SELECT * FROM memories ORDER BY id",
                "SELECT * FROM personas ORDER BY id",
                "SELECT * FROM dreams ORDER BY id",
                "SELECT rowid FROM memories_fts WHERE memories_fts MATCH 'currency' ORDER BY rowid",
            )
        ]

    db_path().parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db_path())) as conn:
        conn.executescript((Path(__file__).parent / "fixtures/schema_060.sql").read_text())
        conn.executemany(
            """INSERT INTO memories(uuid, scope, text, kind, pinned, forgotten, superseded_by, created_at, updated_at)
               VALUES (?, ?, ?, 'fact', ?, ?, ?, '2026-01-01', '2026-01-01')""",
            [("a", NEW, "Currency USD", 0, 0, "b"), ("b", NEW, "Currency EUR", 1, 0, None),
             ("c", "global", "Currency GBP", 0, 1, None)],
        )
        conn.execute("INSERT INTO personas VALUES (1,'p',?,'soul','Brief','2026-01-01')", (NEW,))
        conn.execute("INSERT INTO dreams VALUES (1,'d',?,'rem','Review','2026-01-01')", (NEW,))
        conn.commit()
        baseline = snapshot(conn)
        assert baseline[-1] == [(1,), (2,), (3,)]

    for _ in range(2):
        reset()
        service = get_service()
        assert snapshot(service.store.conn) == baseline
        assert json.loads(json.dumps(service.export_rows())) == [
            {"text": "Currency EUR", "scope": NEW, "kind": "fact", "pinned": True, "tier": "durable"}
        ]
    with zipfile.ZipFile(create_backup(tmp_path / "fixture.zip", include_secrets=False)) as archive:
        database = archive.extract("memory.db", tmp_path / "isolated")
    with closing(sqlite3.connect(database)) as conn:
        assert snapshot(conn) == baseline


def test_existing_skill_modes_survive_migration():
    from memoryforge.service import reset

    store = get_service().store
    with store.registry_transaction(write=True) as conn:
        conn.execute("DELETE FROM schema_migrations WHERE name='autonomous_skills_v1'")
        conn.execute("DROP TABLE skill_modes")
        conn.execute("""CREATE TABLE skill_modes(
            scope TEXT PRIMARY KEY, mode TEXT NOT NULL CHECK(mode IN ('off','review','auto')))""")
        conn.execute("INSERT INTO skill_modes VALUES (?, 'auto')", (NEW,))
    reset()
    skills = get_service().skills(NEW)
    assert skills.mode() == "auto"
    assert skills.mode("autonomous") == "autonomous"
