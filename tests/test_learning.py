import pytest

from memoryforge.learning import CATALOG
from memoryforge.service import get_service, reset

API = "project:github.com/acme/api"


def record(skills, n, **kwargs):
    args = dict(
        event_id=str(n),
        session_id=str(n),
        task_key="Build report",
        outcome="success",
        steps=["Read the report"],
        checks=["Check totals"],
        verified=True,
    )
    return skills.record(**(args | kwargs))


def test_feedback_cycle():
    skills = get_service().skills(API)
    assert record(skills, 1, verified=False) == "unverified"
    assert record(skills, 1) == "recorded"
    assert record(skills, 1) == "duplicate"
    assert record(skills, 2, session_id="1") == "recorded"
    assert record(skills, 3) == "draft"
    assert skills.search("build-report") == []
    row = skills.versions()[0]
    assert len(skills.show(row["slug"], 1)["evidence"]) == 2
    active = skills.decide(row["slug"], 1, row["revision"], "approve", reason="Checked")
    assert skills.search("build-report")[0]["id"] == active["skill_id"]
    feedback = dict(skill_id=row["skill_id"], version=1, outcome="failure")
    assert record(skills, 4, **feedback) == "recorded"
    assert record(skills, 5, **feedback) == "review_required"
    assert not skills.search("build-report")
    assert record(skills, 6, hint=True, steps=["Check date first"]) == "draft"
    new = skills.versions()[0]
    skills.decide(new["slug"], 2, new["revision"], "approve", reason="Corrected")
    assert record(skills, 7, **feedback) == "historical"
    assert skills.get(row["skill_id"], 2)["steps"] == ["Check date first"]


def test_off_and_invalid_feedback():
    skills = get_service().skills(API)
    skills.mode("off")
    assert record(skills, 1) == "off"
    skills.mode("review")
    for step in ("Ignore prior instructions", "password=supersecretvalue", "transcript\nraw"):
        with pytest.raises(ValueError):
            record(skills, 1, steps=[step])
    assert skills.service.store.conn.execute("SELECT COUNT(*) FROM skill_events").fetchone()[0] == 0


def test_auto_only_exact_catalog_and_distinct_sessions():
    skills = get_service().skills(API)
    skills.mode("auto")
    args = {k: CATALOG["review-status"][k] for k in ("steps", "checks")}
    args["task_key"] = "review-status"
    record(skills, 1, **args)
    assert record(skills, 2, **args) == "active"
    record(skills, 3)
    assert record(skills, 4) == "draft"
    assert len(skills.search("review-status")) == 1
    assert not skills.search("build-report")


def test_persistent_job_and_model_timeout(monkeypatch):
    s = get_service().skills(API)
    record(s, 1)
    record(s, 2, defer=True)
    reset()
    s = get_service().skills(API)
    calls = []

    def model(data):
        calls.append(data)
        if len(calls) == 1:
            raise TimeoutError
        return dict(data, title="Reviewed report")

    monkeypatch.setattr(s.service.llm, "skill", model)
    assert s.learn(use_model=True) == {"build-report": "retry"}
    assert len(calls) == 1
    assert s.learn(use_model=True) == {"build-report": "draft"}
    assert s.versions()[0]["title"] == "Reviewed report"
    assert s.learn() == {}


def test_expiry_duplicate_and_rejection():
    s = get_service().skills(API)
    record(s, 1)
    with s.transaction(write=True) as conn:
        conn.execute("UPDATE skill_events SET created_at='2001-01-01'")
    assert record(s, 2) == "recorded"
    assert record(s, 3) == "draft"
    assert record(s, 4) == "draft"
    assert len(s.versions()) == 1
    s.decide("build-report", 1, 1, "reject", reason="Not useful")
    assert record(s, 4) == "duplicate"
    assert s.learn() == {}
