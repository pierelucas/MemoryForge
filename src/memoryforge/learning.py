"""Bounded learning from structured, verified outcomes. No instruction execution."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

from memoryforge.db import utc_now
from memoryforge.llm import LLMError
from memoryforge.scope import ScopeError
from memoryforge.skills import _JOIN, Skills, clean, content, slugify, validate

# Auto activation requires an exact match to a local, immutable read-only recipe.
CATALOG = {
    "review-status": {
        "title": "Review status",
        "description": "Inspect repository status",
        "triggers": ["review-status"],
        "prerequisites": ["An open repository"],
        "steps": ["Read the repository status"],
        "checks": ["Identify changed files"],
        "pitfalls": ["Do not modify files"],
    }
}


def _offset(**kwargs):
    return (datetime.now(timezone.utc) + timedelta(**kwargs)).replace(microsecond=0).isoformat()


class Learning(Skills):
    def search(self, task, *, across_scopes=False):
        query = clean(task).casefold()
        scopes = [key for key in self.ctx.read_scopes if key != "global"]
        local_count = len(scopes)
        distances = {key: index for index, key in enumerate(scopes)}
        marks = ",".join("?" for _ in scopes)
        condition = "s.scope != 'global'" if across_scopes else f"s.scope IN ({marks})"
        with self.transaction() as conn:
            rows = conn.execute(
                f"""SELECT s.id,s.scope,s.slug,v.version,v.title,v.description,v.triggers
                FROM skills s JOIN skill_versions v ON v.skill_id=s.id AND v.version=s.active_version
                WHERE {condition} AND s.disabled_at IS NULL AND v.status='active'""",
                () if across_scopes else scopes,
            ).fetchall()
        nearest = {}
        for row in rows:
            distance = distances.get(row["scope"], local_count)
            key = row["id"] if across_scopes else row["slug"]
            if key not in nearest or distance < nearest[key][0]:
                nearest[key] = (distance, row)
        hits = []
        for distance, row in nearest.values():
            triggers = [t.casefold() for t in json.loads(row["triggers"])]
            exact = query in triggers
            text = " ".join([row["slug"], row["title"], row["description"], *triggers]).casefold()
            if exact or query in text or any(t in query for t in triggers):
                hits.append((distance >= local_count, not exact, distance, row["id"], dict(row)))
        results = []
        for foreign, _, _, _, hit in sorted(hits):
            if foreign:
                try:
                    self.service.context(hit["scope"])
                except ScopeError:
                    continue  # Archived projects and invalid bindings are unavailable.
            results.append(hit)
            if len(results) == 3:
                break
        return results

    def mode(self, value=None):
        with self.transaction(write=value is not None) as conn:
            if value is not None:
                if value not in ("off", "review", "auto", "autonomous"):
                    raise ValueError("Invalid mode")
                conn.execute("INSERT OR REPLACE INTO skill_modes VALUES (?,?)", (self.scope, value))
                if value == "off":
                    conn.execute("DELETE FROM skill_jobs WHERE scope=?", (self.scope,))
            return self._mode(conn)

    def record(
        self,
        event_id,
        session_id,
        task_key,
        outcome,
        steps,
        checks,
        *,
        verified=False,
        skill_id=None,
        version=None,
        hint=False,
        defer=False,
    ):
        mode = self.mode()
        if mode == "off":
            return "off"
        reported = verified is not True and not hint
        if reported and mode != "autonomous":
            return "unverified"
        if outcome not in ("success", "failure") or (skill_id is None) != (version is None):
            raise ValueError("Invalid feedback")
        event_id, session_id = clean(event_id, 128), clean(session_id, 128)
        key = slugify(task_key)
        if hint:
            outcome = "hint"
        body = validate(
            dict(title=key, description=key, triggers=[key], prerequisites=[], steps=steps, checks=checks, pitfalls=[])
        )
        summary = json.dumps({"steps": body["steps"], "checks": body["checks"]}, ensure_ascii=False)
        self.compact()
        disabled = False
        with self.transaction(write=True) as conn:
            current = self._mode(conn)
            if current == "off":
                return "off"
            if reported and current != "autonomous":
                return "unverified"
            stored = "agent_" + outcome if reported else outcome
            row = None
            if skill_id is not None:
                row = conn.execute(
                    _JOIN + "WHERE s.scope=? AND s.id=? AND v.version=?", (self.scope, skill_id, version)
                ).fetchone()
                if not row:
                    raise ValueError("Unknown version")
                key = row["slug"]
            inserted = conn.execute(
                """INSERT INTO skill_events VALUES(?,?,?,?,?,?,?,?,?)
                ON CONFLICT(scope,event_id) DO NOTHING""",
                (self.scope, event_id, session_id, key, stored, summary, skill_id, version, utc_now()),
            )
            if not inserted.rowcount:
                return "duplicate"
            if row and row["active_version"] != version:
                return "historical"
            if outcome == "failure":
                if current == "autonomous":
                    conn.execute("DELETE FROM skill_jobs WHERE scope=? AND task_key=?", (self.scope, key))
                if row and not row["disabled_at"]:
                    last = conn.execute(
                        """SELECT session_id,outcome FROM skill_events
                        WHERE skill_id=? AND version=? AND outcome!='hint'
                        AND (? OR outcome IN ('success','failure')) ORDER BY rowid DESC LIMIT 2""",
                        (skill_id, version, current == "autonomous"),
                    ).fetchall()
                    if len({r[0] for r in last if r[1] in ("failure", "agent_failure")}) == 2:
                        self._transition(
                            conn, row, "disable", "feedback", "Review required after two failures in separate sessions"
                        )
                        disabled = True
            elif hint or self._samples(conn, key):
                conn.execute(
                    """INSERT INTO skill_jobs(scope,task_key) VALUES (?,?)
                    ON CONFLICT(scope,task_key) DO UPDATE SET token=NULL,lease_until=NULL""",
                    (self.scope, key),
                )
            else:
                return "recorded"
        if disabled:
            self.service._sync(self.scope)
            return "review_required"
        if outcome == "failure" or defer:
            return "recorded"
        return self._run(key)

    def _mode(self, conn):
        row = conn.execute("SELECT mode FROM skill_modes WHERE scope=?", (self.scope,)).fetchone()
        return row[0] if row else "review"

    def _samples(self, conn, key):
        autonomous = self._mode(conn) == "autonomous"
        rows = conn.execute(
            """SELECT event_id,session_id,outcome,sanitized_summary,skill_id,version FROM skill_events
             WHERE scope=? AND task_key=? AND (? OR outcome IN ('success','hint')) AND created_at>=?
             AND sanitized_summary!='' ORDER BY rowid DESC""",
            (self.scope, key, autonomous, _offset(days=-30)),
        )
        distinct = {}
        for row in rows:
            if row["outcome"] in ("failure", "agent_failure"):
                break
            if row["outcome"] == "hint":
                if not distinct:
                    return [row]
                break
            if autonomous and distinct:
                previous = next(iter(distinct.values()))
                if (previous["skill_id"], previous["version"]) != (row["skill_id"], row["version"]):
                    break
            distinct.setdefault(row["session_id"], row)
            if len(distinct) == 2:
                return list(distinct.values())
        return []

    def assign(self, task_key, slug):
        key = slugify(task_key)
        with self.transaction(write=True) as conn:
            conn.execute(
                "UPDATE skill_jobs SET paused=0,token=NULL,lease_until=NULL WHERE scope=? AND task_key=? AND paused=1",
                (self.scope, key),
            )
        return self._run(key, selected=slug)

    def compact(self):
        with self.transaction(write=True) as conn:
            cutoff = _offset(days=-30)
            conn.execute(
                """DELETE FROM skill_events WHERE scope=? AND created_at<? AND NOT EXISTS
                (SELECT 1 FROM skill_evidence b WHERE b.scope=skill_events.scope AND b.event_id=skill_events.event_id)""",
                (self.scope, cutoff),
            )
            conn.execute(
                """UPDATE skill_events SET session_id='',sanitized_summary='' WHERE scope=? AND created_at<?
                AND sanitized_summary!=''""",
                (self.scope, cutoff),
            )

    def learn(self, *, use_model=False, resume=False, limit=8):
        self.compact()
        with self.transaction(write=resume) as conn:
            if resume:
                conn.execute("UPDATE skill_jobs SET paused=0 WHERE scope=?", (self.scope,))
            keys = conn.execute(
                """SELECT task_key FROM skill_jobs WHERE scope=? AND paused=0
                AND (lease_until IS NULL OR lease_until<=?) ORDER BY rowid LIMIT ?""",
                (self.scope, utc_now(), max(1, min(32, limit))),
            ).fetchall()
        return {r[0]: self._run(r[0], use_model) for r in keys}

    def _run(self, key, use_model=False, *, selected=None):
        token = uuid.uuid4().hex
        args = (self.scope, key)
        with self.transaction(write=True) as conn:
            if not conn.execute(
                """UPDATE skill_jobs SET token=?,lease_until=? WHERE scope=? AND task_key=?
                AND paused=0 AND (lease_until IS NULL OR lease_until<=?)""",
                (token, _offset(seconds=60), *args, utc_now()),
            ).rowcount:
                return "pending"
            mode = self._mode(conn)
            samples = self._samples(conn, key)
            if not samples:
                conn.execute("DELETE FROM skill_jobs WHERE scope=? AND task_key=?", args)
                return "expired"
            matches = [
                r
                for r in conn.execute(_JOIN + "WHERE s.scope=? AND v.status='active'", (self.scope,))
                if r["slug"] == key or key in [slugify(t) for t in json.loads(r["triggers"])]
            ]
            if selected:
                matches = [r for r in matches if r["slug"] == selected]
                if not matches:
                    raise ValueError("Invalid manual assignment")
            if len(matches) > 1:
                conn.execute("UPDATE skill_jobs SET paused=1 WHERE scope=? AND task_key=?", args)
                return "ambiguous"
            slug = matches[0]["slug"] if matches else key
            before = conn.execute("SELECT revision FROM skills WHERE scope=? AND slug=?", (self.scope, slug)).fetchone()

        example = json.loads(samples[0]["sanitized_summary"])
        conflict = len({r["sanitized_summary"] for r in samples}) > 1
        recipe = CATALOG.get(key)
        auto = (
            not conflict
            and not use_model
            and recipe
            and not matches
            and not before
            and len(samples) == 2
            and all(recipe[k] == v for k, v in example.items())
        )
        data = (
            recipe
            if auto
            else dict(
                title=key.replace("-", " ").title(),
                description="Procedure for " + key,
                triggers=[key],
                prerequisites=["Verify the task context"],
                **example,
                pitfalls=["Resolve conflicting evidence before use" if conflict else "Stop if a check fails"],
            )
        )
        if matches:
            data = {**content(matches[0]), **example}
            if conflict:
                data["pitfalls"] = ["Resolve conflicting evidence before use", *data["pitfalls"][:19]]
        if use_model:
            try:
                data = validate(self.service.llm.skill(data))
            except (TimeoutError, LLMError, ValueError):
                with self.transaction(write=True) as conn:
                    conn.execute("UPDATE skill_jobs SET token=NULL,lease_until=NULL WHERE token=?", (token,))
                return "retry"
        with self.transaction(write=True) as conn:
            if not conn.execute("SELECT 1 FROM skill_jobs WHERE token=? AND paused=0", (token,)).fetchone():
                return "superseded"
            current = conn.execute(
                "SELECT revision FROM skills WHERE scope=? AND slug=?", (self.scope, slug)
            ).fetchone()
            if before != current or mode != self._mode(conn):
                conn.execute("UPDATE skill_jobs SET token=NULL,lease_until=NULL WHERE token=?", (token,))
                return "conflict"
            # A revision must be demonstrated against the exact currently enabled version.
            base = matches[0] if matches else None
            promote = (
                mode == "autonomous" and len(samples) == 2 and not conflict and not use_model
                and all(row["outcome"] in ("success", "agent_success") for row in samples)
                and (
                    (not before and not base and samples[0]["skill_id"] is None)
                    or (base is not None and not base["disabled_at"]
                        and samples[0]["skill_id"] == base["skill_id"]
                        and samples[0]["version"] == base["version"])
                )
            )
            result = self._draft(
                conn,
                slug,
                data,
                evidence=[r["event_id"] for r in samples],
                actor="learning",
                reason="conflicting evidence" if conflict else "structured feedback",
            )
            status = result["status"]
            if promote and status == "draft" and not conn.execute(
                """SELECT 1 FROM skill_versions WHERE skill_id=? AND content_hash=?
                AND status IN ('rejected','invalid')""", (result["skill_id"], result["content_hash"])
            ).fetchone():
                conn.executemany(
                    "INSERT OR IGNORE INTO skill_evidence VALUES(?,?,?,?)",
                    [(self.scope, result["skill_id"], result["version"], r["event_id"]) for r in samples],
                )
                self._transition(conn, result, "approve", "autonomous", "Matching outcomes in two sessions")
                status = "active"
            elif auto and mode == "auto":
                self._transition(conn, result, "approve", "catalog", "Exact read-only recipe")
                status = "active"
            conn.execute("DELETE FROM skill_jobs WHERE token=?", (token,))
        if status == "active":
            self.service._sync(self.scope)
        return status
