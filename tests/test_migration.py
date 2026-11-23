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
