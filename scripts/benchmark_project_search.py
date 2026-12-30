"""Run from the candidate venv, passing a trusted pre-P2 checkout as the sole argument."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter

SCOPE = "project:github.com/example/api"


def fixture(path):
    from memoryforge.config import load_config
    from memoryforge.db import Store, pack_vec
    from memoryforge.embed import HashEmbedder
    from memoryforge.service import MemoryService

    store = Store(path)
    embed = HashEmbedder()
    service = MemoryService(load_config(), store=store, embedder=embed)
    skills = service.skills(SCOPE)
    with store.registry_transaction(write=True) as conn:
        for i in range(10000):
            scope = SCOPE if i < 1000 else f"project:github.com/example/repo{i // 1000}"
            text = f"Synthetic case{i % 100} item{i}"
            conn.execute(
                """INSERT INTO memories(uuid,scope,text,embedding,kind,created_at,updated_at)
                VALUES(?,?,?,?,'fact','2026-01-01','2026-01-01')""",
                (str(i), scope, text, pack_vec(embed.embed_many([text])[0])),
            )
        for i in range(500):
            key = f"case{i}"
            data = dict(
                title=key,
                description=key,
                triggers=[key],
                steps=["Read"],
                checks=["Check"],
                prerequisites=[],
                pitfalls=[],
            )
            row = skills._draft(conn, key, data)
            skills._transition(conn, row, "approve", "fixture", "benchmark")
    store.close()


def measure(path):
    from memoryforge.config import load_config
    from memoryforge.db import Store
    from memoryforge.embed import HashEmbedder
    from memoryforge.service import MemoryService

    service = MemoryService(load_config(), store=Store(path), embedder=HashEmbedder())

    def timing(search):
        samples = []
        for i in range(110):
            started = perf_counter()
            rows = search(f"case{i % 100}")
            duration = (perf_counter() - started) * 1000
            if not rows:
                raise RuntimeError("empty search")
            if i >= 10:
                samples.append(duration)
        return sorted(samples)[94]

    index = "INDEXED BY idx_live_scope" if hasattr(service, "skills") else ""
    queries = [
        (
            f"SELECT uuid, embedding FROM memories {index} WHERE forgotten=0 AND superseded_by IS NULL AND scope IN (?) AND embedding IS NOT NULL",
            (SCOPE,),
        ),
        (
            "SELECT m.uuid,bm25(memories_fts) FROM memories_fts JOIN memories m ON m.id=memories_fts.rowid WHERE memories_fts MATCH ? AND m.forgotten=0 AND m.superseded_by IS NULL AND m.scope IN (?) ORDER BY 2 LIMIT 30",
            ("case1", SCOPE),
        ),
    ]
    plans = [
        [r[3] for r in service.store.conn.execute("EXPLAIN QUERY PLAN " + query, params)] for query, params in queries
    ]
    result = {"plans": plans, "memory_ms": timing(lambda q: service.search(q, scope=SCOPE, include_global=False))}
    if hasattr(service, "skills"):
        result["skill_ms"] = timing(service.skills(SCOPE).search)
    service.close()
    print(json.dumps(result))


def compare(baseline):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        os.environ.update(
            MEMORYFORGE_CONFIG_DIR=str(root / "config"),
            MEMORYFORGE_DATA_DIR=str(root / "data"),
            MEMORYFORGE_EMBED="hash",
        )
        os.environ.pop("MEMORYFORGE_DEMO", None)
        path = root / "fixture.db"
        fixture(path)
        results = []
        for checkout in (baseline, Path(__file__).resolve().parents[1]):
            if not (checkout / "src/memoryforge/service.py").is_file():
                raise ValueError("Invalid source checkout")
            result = subprocess.check_output(
                [sys.executable, __file__, "--measure", str(path)],
                text=True,
                env={**os.environ, "PYTHONPATH": str(checkout.resolve() / "src")},
            )
            results.append(json.loads(result))
        ratio = results[1]["memory_ms"] / results[0]["memory_ms"]
        print(json.dumps(dict(baseline=results[0], candidate=results[1], ratio=ratio), indent=2))
        if ratio > 1.2:
            raise SystemExit("p95 regression exceeds 20%")


if __name__ == "__main__":
    if sys.argv[1] == "--measure":
        measure(Path(sys.argv[2]))
    else:
        compare(Path(sys.argv[1]))
