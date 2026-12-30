"""Versioned instructions. Bind to a validated context before accessing any rows."""

from __future__ import annotations

import hashlib
import json
import re
import uuid

from memoryforge.db import utc_now
from memoryforge.safety import contains_secret
from memoryforge.scope import ScopeError

LISTS = ("triggers", "prerequisites", "steps", "checks", "pitfalls")
FIELDS = ("title", "description", *LISTS)


def clean(text, limit=500):
    if not isinstance(text, str) or not text.strip() or len(text) > limit or contains_secret(text):
        raise ValueError("Invalid or sensitive skill text")
    if any(ord(c) < 32 for c in text) or re.search(
        r"ignore (all |the )?(previous|prior)|system prompt|<\|.*?\|>|developer message", text, re.I
    ):
        raise ValueError("Untrusted instruction")
    return text.strip()


def slugify(value):
    slug = re.sub("[^a-z0-9]+", "-", clean(value, 128).lower()).strip("-")
    if not slug or len(slug) > 64:
        raise ValueError("Invalid skill slug")
    return slug


def validate(data):
    if not isinstance(data, dict) or set(data) != set(FIELDS):
        raise ValueError("Invalid skill fields")
    result = {"title": clean(data["title"], 120), "description": clean(data["description"])}
    for key in LISTS:
        values = data[key]
        if not isinstance(values, list) or len(values) > 20 or (not values and key in ("triggers", "steps", "checks")):
            raise ValueError("Invalid skill list")
        result[key] = [clean(item) for item in values]
        if key == "triggers":
            for trigger in result[key]:
                slugify(trigger)
    return result


def content(row):
    return {key: json.loads(row[key]) if key in LISTS else row[key] for key in FIELDS}


def _audit(conn, row, action, actor, reason):
    conn.execute(
        "INSERT INTO skill_decisions VALUES (?,?,?,?,?,?)",
        (row["skill_id"], row["version"], action, clean(actor), clean(reason), utc_now()),
    )


_JOIN = """SELECT v.*,s.slug,s.active_version,s.disabled_at,s.revision FROM skill_versions v
           JOIN skills s ON s.id=v.skill_id """


class Skills:
    def __init__(self, service, context):
        self.service = service
        self.ctx = context
        self.scope = context.skill_scope
        self.transaction = service.store.registry_transaction

    def versions(self):
        with self.transaction() as conn:
            return [
                dict(row)
                for row in conn.execute(_JOIN + "WHERE s.scope=? ORDER BY s.slug,v.version DESC", (self.scope,))
            ]

    def _row(self, conn, slug, version):
        row = conn.execute(
            _JOIN + "WHERE s.scope=? AND s.slug=? AND v.version=?", (self.scope, slug, version)
        ).fetchone()
        if not row:
            raise KeyError(slug)
        return row

    def show(self, slug, version):
        with self.transaction() as conn:
            row = self._row(conn, slug, version)
            evidence = conn.execute(
                """SELECT e.event_id,e.outcome,e.sanitized_summary FROM skill_evidence b
                JOIN skill_events e USING(scope,event_id) WHERE b.skill_id=? AND b.version=?""",
                (row["skill_id"], version),
            )
            base = content(self._row(conn, slug, row["active_version"])) if row["active_version"] else None
            return {**dict(row), **content(row), "current": base, "evidence": [dict(e) for e in evidence]}

    def draft(self, slug, data, *, evidence=()):
        with self.transaction(write=True) as conn:
            return self._draft(conn, slug, data, evidence=evidence)

    def _draft(self, conn, slug, data, *, evidence=(), copied_from=None, actor="user", reason="proposal"):
        if slugify(slug) != slug:
            raise ValueError("Invalid slug")
        body = validate(data)
        digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        conn.execute(
            "INSERT INTO skills(id,scope,slug) VALUES(?,?,?) ON CONFLICT(scope,slug) DO NOTHING",
            (str(uuid.uuid4()), self.scope, slug),
        )
        skill = conn.execute("SELECT * FROM skills WHERE scope=? AND slug=?", (self.scope, slug)).fetchone()
        sid = skill["id"]
        duplicate = conn.execute(
            """SELECT version FROM skill_versions WHERE skill_id=? AND content_hash=?
            AND status IN ('draft','active') AND (status='active' OR base_version IS ?)""",
            (sid, digest, skill["active_version"]),
        ).fetchone()
        if duplicate and not copied_from:
            return dict(self._row(conn, slug, duplicate[0]))
        version = conn.execute(
            "SELECT coalesce(max(version),0)+1 FROM skill_versions WHERE skill_id=?", (sid,)
        ).fetchone()[0]
        conn.execute(
            """INSERT INTO skill_versions(skill_id,version,scope,base_version,status,title,description,
            triggers,prerequisites,steps,checks,pitfalls,content_hash,created_at,copied_from)
            VALUES(?,?,?,?,'draft',?,?,?,?,?,?,?,?,?,?)""",
            (
                sid,
                version,
                self.scope,
                skill["active_version"],
                body["title"],
                body["description"],
                *(json.dumps(body[key], ensure_ascii=False) for key in LISTS),
                digest,
                utc_now(),
                copied_from,
            ),
        )
        conn.executemany(
            "INSERT INTO skill_evidence VALUES(?,?,?,?)", [(self.scope, sid, version, e) for e in evidence]
        )
        conn.execute("UPDATE skills SET revision=revision+1 WHERE id=?", (sid,))
        row = self._row(conn, slug, version)
        _audit(conn, row, "rollback" if copied_from else "draft", actor, reason)
        return dict(row)

    def decide(self, slug, version, revision, action, *, reason, actor="user"):
        with self.transaction(write=True) as conn:
            row = self._row(conn, slug, version)
            if revision != row["revision"]:
                raise ValueError("Stale revision")
            if action == "rollback" and row["status"] == "retired":
                ids = [
                    r[0]
                    for r in conn.execute(
                        "SELECT event_id FROM skill_evidence WHERE skill_id=? AND version=?", (row["skill_id"], version)
                    )
                ]
                return self._draft(
                    conn, slug, content(row), copied_from=version, evidence=ids, actor=actor, reason=reason
                )
            self._transition(conn, row, action, actor, reason)
            result = dict(self._row(conn, slug, version))
        self.service._sync(self.scope)
        return result

    def _transition(self, conn, row, action, actor, reason):
        sid = row["skill_id"]
        version = row["version"]
        if action == "disable" and row["active_version"] == version and not row["disabled_at"]:
            conn.execute("UPDATE skills SET disabled_at=? WHERE id=?", (utc_now(), sid))
        elif action in ("approve", "reject") and row["status"] == "draft":
            if action == "approve":
                if row["base_version"] != row["active_version"]:
                    raise ValueError("Stale base version")
                conn.execute("UPDATE skill_versions SET status='retired' WHERE skill_id=? AND status='active'", (sid,))
                conn.execute("UPDATE skills SET active_version=?, disabled_at=NULL WHERE id=?", (version, sid))
            conn.execute(
                "UPDATE skill_versions SET status=? WHERE skill_id=? AND version=?",
                ("active" if action == "approve" else "rejected", sid, version),
            )
        else:
            raise ValueError("Invalid skill transition")
        conn.execute("UPDATE skills SET revision=revision+1 WHERE id=?", (sid,))
        _audit(conn, row, action, actor, reason)

    def get(self, skill_id, version):
        with self.transaction() as conn:
            row = conn.execute(
                _JOIN
                + """WHERE s.id=? AND s.active_version=v.version AND v.version=?
                 AND v.status='active' AND s.disabled_at IS NULL""",
                (skill_id, version),
            ).fetchone()
            if not row or row["scope"] not in self.ctx.read_scopes or row["scope"] == "global":
                raise ScopeError("scope_invalid")
            return {**dict(row), **content(row)}
