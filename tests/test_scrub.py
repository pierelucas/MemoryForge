from typer.testing import CliRunner

from memoryforge.cli import app
from memoryforge.config import load_config
from memoryforge.paths import data_dir, db_path
from memoryforge.service import MemoryService, get_service

# Split so secret scanners do not flag the test file.
TOKEN = "gh" + "p_" + "abcdefghijklmnopqrstuvwx1234"


def _legacy_rows(service: MemoryService) -> dict:
    """Write texts the way an older build could have stored them."""
    store = service.store
    vector = service.embedder.embed_many(["x"])[0]
    leaked = store.insert(
        text=f"Deploy token is {TOKEN} for CI.",
        scope="project:github.com/acme/app",
        kind="fact",
        source="legacy",
        embedding=vector,
    )
    hidden = store.insert(
        text=f"OPENAI_API_KEY={TOKEN}", scope="global", kind="fact", source="legacy", embedding=vector
    )
    store.forget(hidden["id"])
    clean = store.insert(text="Port ist 4737.", scope="global", kind="fact", source="legacy", embedding=vector)
    store.set_persona("global", "soul", f"Never print {TOKEN}.")
    store.insert_dream("global", "sweep", f"Saw {TOKEN} twice.")
    return {"leaked": leaked, "hidden": hidden, "clean": clean}


def test_dry_run_reports_ids_but_changes_nothing():
    service = MemoryService(load_config())
    rows = _legacy_rows(service)
    result = service.scrub()
    assert result["found"] == 4
    assert result["changed"] == 0
    ids = {item["id"] for item in result["items"]}
    assert rows["leaked"]["id"] in ids and rows["hidden"]["id"] in ids
    assert rows["clean"]["id"] not in ids
    # The report never carries the text itself.
    assert all("text" not in item for item in result["items"])
    assert TOKEN in service.store.get(rows["leaked"]["id"])["text"]


def test_apply_redacts_every_copy_on_disk():
    service = MemoryService(load_config())
    rows = _legacy_rows(service)
    before = service.store.get(rows["leaked"]["id"])
    result = service.scrub(apply=True)
    assert result["changed"] == 4
    after = service.store.get(rows["leaked"]["id"])
    assert after["text"] == "Deploy token is [redacted] for CI."
    assert after["updated_at"] == before["updated_at"]
    assert service.scrub()["found"] == 0
    service.store.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    blobs = [db_path().read_bytes()]
    wal = db_path().with_name(db_path().name + "-wal")
    if wal.exists():
        blobs.append(wal.read_bytes())
    for path in (data_dir() / "vault").rglob("*.md"):
        blobs.append(path.read_bytes())
    assert all(TOKEN.encode() not in blob for blob in blobs)
    # The full-text index stores tokens separately; it must not keep them either.
    assert b"abcdefghijklmnopqrstuvwx1234" not in blobs[0]
    # Search still finds the redacted row by its remaining words.
    assert service.search("deploy", scope="project:github.com/acme/app")


def test_cli_exit_codes():
    service = get_service()
    _legacy_rows(service)
    runner = CliRunner()
    dry = runner.invoke(app, ["scrub"])
    assert dry.exit_code == 1
    assert TOKEN not in dry.stdout
    assert "--apply" in dry.stdout
    applied = runner.invoke(app, ["scrub", "--apply"])
    assert applied.exit_code == 0, applied.stdout
    assert TOKEN not in applied.stdout
    again = runner.invoke(app, ["scrub"])
    assert again.exit_code == 0
