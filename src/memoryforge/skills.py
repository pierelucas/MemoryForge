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

    def transaction(self, *, write=False):
        # A long-lived host may still hold this object after a detach or archival.
        current = self.service.context(self.ctx.write_scope, repo_scope=self.ctx.repo_scope)
        if current.project_scope != self.ctx.project_scope:
            raise ScopeError("scope_conflict")
        return self.service.store.registry_transaction(write=write)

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

    def _draft(self, conn, slug, data, *, evidence=(), copied_from=None, actor="user", reason="proposal", force=False):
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
        if duplicate and not copied_from and not force:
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
                if conn.execute(
                    "SELECT 1 FROM skill_decisions WHERE skill_id=? AND version=? AND action='invalidate'",
                    (row["skill_id"], version),
                ).fetchone():
                    raise ValueError("Evidence removed")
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
            counts = dict(conn.execute(
                """SELECT outcome, count(DISTINCT session_id) FROM skill_events
                WHERE skill_id=? AND version=? AND session_id!='' AND outcome!='hint' GROUP BY outcome""",
                (skill_id, version),
            ))
            return {**dict(row), **content(row), "evaluation": counts}

    def export(self):
        return {
            "format": "memoryforge.skills.v1",
            "skills": [
                {"slug": r["slug"], "content": content(r)}
                for r in self.versions()
                if r["status"] == "active" and not r["disabled_at"]
            ],
        }

    def import_drafts(self, payload):
        if not isinstance(payload, dict) or payload.get("format") != "memoryforge.skills.v1":
            raise ValueError("Invalid skill format")
        items = payload.get("skills")
        if not isinstance(items, list) or len(items) > 1000:
            raise ValueError("Invalid skill list")
        with self.transaction(write=True) as conn:
            for item in items:
                if not isinstance(item, dict) or set(item) != {"slug", "content"}:
                    raise ValueError("Invalid skill export")
                self._draft(conn, item["slug"], item["content"], reason="import", force=True)
        return len(items)

    def remove_event(self, event_id):
        with self.transaction(write=True) as conn:
            linked = conn.execute(
                _JOIN
                + """JOIN skill_evidence b ON b.skill_id=v.skill_id AND b.version=v.version
                WHERE b.scope=? AND b.event_id=?""",
                (self.scope, event_id),
            ).fetchall()
            for row in linked:
                if row["status"] == "active":
                    if not row["disabled_at"]:
                        self._transition(conn, row, "disable", "user", "Evidence removed")
                    _audit(conn, row, "invalidate", "user", "Evidence removed")
                elif row["status"] in ("draft", "retired"):
                    conn.execute(
                        "UPDATE skill_versions SET status='invalid' WHERE skill_id=? AND version=?",
                        (row["skill_id"], row["version"]),
                    )
                    conn.execute("UPDATE skills SET revision=revision+1 WHERE id=?", (row["skill_id"],))
                    _audit(conn, row, "invalidate", "user", "Evidence removed")
            conn.execute(
                """DELETE FROM skill_jobs WHERE scope=? AND task_key IN
                (SELECT task_key FROM skill_events WHERE scope=? AND event_id=?)""",
                (self.scope, self.scope, event_id),
            )
            if not conn.execute(
                "DELETE FROM skill_events WHERE scope=? AND event_id=?", (self.scope, event_id)
            ).rowcount:
                raise KeyError(event_id)
        self.service._sync(self.scope)
