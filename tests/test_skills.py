import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from memoryforge.service import get_service

API = "project:github.com/acme/api"
WEB = "project:github.com/acme/web"


def guide(step="Read the report"):
    return dict(
        title="Review",
        description="Inspect the report",
        triggers=["report"],
        prerequisites=[],
        steps=[step],
        checks=["Confirm totals"],
        pitfalls=[],
    )


def decide(skills, row, action="approve"):
    return skills.decide(row["slug"], row["version"], row["revision"], action, reason="verified")


def test_lifecycle_and_rollback():
    service = get_service()
    skills = service.skills(API)
    first = decide(skills, skills.draft("report", guide()))
    assert first["status"] == "active"
    with pytest.raises(ValueError):
        service.skills(WEB).get(first["skill_id"], 1)
    decide(skills, skills.draft("report", guide("Invalid")), "reject")
    assert skills.get(first["skill_id"], 1)["steps"] == ["Read the report"]
    third = decide(skills, skills.draft("report", guide("New")))
    with pytest.raises(ValueError):
        skills.get(first["skill_id"], 1)
    draft = skills.decide("report", 1, third["revision"], "rollback", reason="wrong")
    assert draft["version"] == 4 and draft["copied_from"] == 1
    assert skills.get(first["skill_id"], 3)["steps"] == ["New"]
    active = decide(skills, draft)
    decide(skills, active, "disable")
    with pytest.raises(ValueError):
        skills.get(first["skill_id"], 4)
    assert service.store.conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_concurrent_review_and_transaction_failure():
    service = get_service()
    skills = service.skills(API)
    row = skills.draft("report", guide())

    def attempt(_):
        try:
            return decide(skills, row)["status"]
        except ValueError:
            return "conflict"

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(attempt, range(2))) == ["active", "conflict"]
    next_row = skills.draft("report", guide("Second"))
    conn = service.store.conn
    conn.execute("""CREATE TEMP TRIGGER fail BEFORE UPDATE OF active_version ON skills
                 BEGIN SELECT RAISE(ABORT,'interrupt'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        decide(skills, next_row)
    assert [r["status"] for r in skills.versions()] == ["draft", "active"]
    with pytest.raises(sqlite3.IntegrityError), conn:
        conn.execute("UPDATE skill_versions SET title='tamper'")


def test_scoped_evidence_and_events():
    s = get_service()
    with pytest.raises(ValueError):
        s.skills("global")
    with s.store.registry_transaction(write=True) as conn:
        sql = "INSERT INTO skill_events VALUES(?,'event','session','task','success','ok',NULL,NULL,'now')"
        conn.execute(sql, (API,))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(sql, (API,))
    with pytest.raises(sqlite3.IntegrityError):
        s.skills(WEB).draft("report", guide(), evidence=["event"])
    assert not s.skills(WEB).versions()
    row = s.skills(API).draft("report", guide(), evidence=["event"])
    assert s.skills(API).show("report", row["version"])["evidence"][0]["event_id"] == "event"
