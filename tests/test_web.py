from fastapi.testclient import TestClient

from memoryforge.config import load_config
from memoryforge.paths import data_dir
from memoryforge.server import create_app
from memoryforge.service import get_service


def _stored_bytes() -> bytes:
    root = data_dir()
    blobs = []
    if root.exists():
        for path in root.rglob("*"):
            if path.is_file() and not path.is_symlink():
                blobs.append(path.read_bytes())
    return b"".join(blobs)


def test_pages_roundtrip():
    app = create_app()
    with TestClient(app) as client:
        home = client.get("/")
        assert home.status_code == 200
        assert "MemoryForge" in home.text
        assert "New memory" in home.text
        assert 'class="composer"' not in home.text
        assert 'action="/backup"' not in home.text

        created = client.post("/memories", data={"text": "Die UI läuft lokal.", "scope": "global"}, follow_redirects=False)
        assert created.status_code == 303
        page = client.get("/")
        assert "Die UI läuft lokal." in page.text

        saved = client.post(
            "/settings",
            data={
                "enabled": "1",
                "provider": "deepseek",
                "base_url": "https://api.deepseek.com",
                "model_choice": "deepseek-v4-pro",
                "model_custom": "",
                "thinking": "",
                "api_key": "test-key",
            },
            follow_redirects=True,
        )
        assert saved.status_code == 200
        assert "deepseek-v4-pro" in saved.text
        assert 'action="/backup"' in saved.text

        health = client.get("/api/health")
        assert health.json()["status"] == "ok"
        assert health.json()["memories"] >= 1


def test_project_view_opts_into_global_memories():
    app = create_app()
    with TestClient(app) as client:
        client.post("/memories", data={"text": "Globaler Fakt.", "scope": "global"})
        client.post("/memories", data={"text": "Nur hier.", "scope": "project:github.com/acme/demo"})
        page = client.get("/?scope=project:github.com/acme/demo")
        assert page.status_code == 200
        assert "Nur hier." in page.text
        assert "Globaler Fakt." not in page.text
        page = client.get("/?scope=project:github.com/acme/demo&include_global=1")
        assert "Globaler Fakt." in page.text
        assert "read here too" in page.text
        only_global = client.get("/?scope=global")
        assert "Nur hier." not in only_global.text
        assert "Globaler Fakt." in only_global.text


def test_language_switch_is_saved_and_defaults_to_english():
    app = create_app()
    with TestClient(app) as client:
        home = client.get("/")
        assert '<html lang="en">' in home.text
        assert "New memory" in home.text

        client.post("/settings", data={"lang": "de"}, follow_redirects=True)
        german = client.get("/")
        assert '<html lang="de">' in german.text
        assert "Neue Erinnerung" in german.text
        assert load_config().ui.lang == "de"

        client.post("/settings", data={"lang": "fr"}, follow_redirects=True)
        assert load_config().ui.lang == "en"
        assert "New memory" in client.get("/").text


def test_moving_a_memory_to_another_scope():
    app = create_app()
    with TestClient(app) as client:
        client.post("/memories", data={"text": "Gehört woanders hin.", "scope": "project:github.com/acme/old"})
        memory = get_service().list_memories("project:github.com/acme/old")[0]

        moved = client.post(
            f"/memories/{memory['id']}",
            data={"text": memory["text"], "scope": "project:github.com/acme/old", "memory_scope": "project:github.com/acme/new"},
            follow_redirects=False,
        )
        assert moved.status_code == 303
        assert "scope=project%3Agithub.com/acme/new" in moved.headers["location"]
        assert "Gehört woanders hin." in client.get("/?scope=project:github.com/acme/new").text
        assert "Gehört woanders hin." not in client.get("/?scope=project:github.com/acme/old").text
        assert get_service().store.get(memory["id"])["scope"] == "project:github.com/acme/new"


def test_moving_into_a_duplicate_is_rejected():
    app = create_app()
    with TestClient(app) as client:
        client.post("/memories", data={"text": "Doppelt.", "scope": "global"})
        client.post("/memories", data={"text": "Doppelt.", "scope": "project:github.com/acme/demo"})
        global_row = get_service().list_memories("global")[0]

        rejected = client.post(
            f"/memories/{global_row['id']}",
            data={"text": "Doppelt.", "scope": "global", "memory_scope": "project:github.com/acme/demo"},
            follow_redirects=False,
        )
        assert rejected.status_code == 422
        assert f'aria-describedby="edit-error-{global_row["id"]}"' in rejected.text
        assert get_service().store.get(global_row["id"])["scope"] == "global"


def test_editing_into_a_duplicate_in_the_same_scope_is_rejected():
    app = create_app()
    with TestClient(app) as client:
        client.post("/memories", data={"text": "Eins.", "scope": "global"})
        client.post("/memories", data={"text": "Zwei.", "scope": "global"})
        first = next(row for row in get_service().list_memories("global") if row["text"] == "Eins.")

        rejected = client.post(
            f"/memories/{first['id']}",
            data={"text": "Zwei.", "scope": "global", "memory_scope": "global"},
            follow_redirects=False,
        )
        assert rejected.status_code == 422
        assert f'aria-describedby="edit-error-{first["id"]}">Zwei.</textarea>' in rejected.text
        assert get_service().store.get(first["id"])["text"] == "Eins."


def test_empty_project_page_has_one_hint_and_no_delete_link():
    app = create_app()
    with TestClient(app) as client:
        page = client.get("/?scope=project:github.com/acme/empty")
        assert page.text.count("Nothing in this project yet.") == 1
        assert "/scopes/forget" not in page.text


def test_deleting_a_scope_erases_related_data_from_disk():
    token = "PURGE-TOKEN-9f3c1a7e-scope-secret"
    other = "Andere Scope bleibt stehen."
    scope = "project:github.com/acme/purge"
    kept = "project:github.com/acme/keep"
    app = create_app()
    with TestClient(app) as client:
        client.post("/memories", data={"text": f"Aktiv {token}.", "scope": scope})
        client.post("/memories", data={"text": f"Vergessen {token}.", "scope": scope})
        client.post("/memories", data={"text": f"Ersetzt {token}.", "scope": scope})
        client.post("/memories", data={"text": other, "scope": kept})
        service = get_service()
        forgotten = service.store.find_exact(scope, f"Vergessen {token}.")
        service.forget(forgotten["id"])
        old = service.store.find_exact(scope, f"Ersetzt {token}.")
        current = service.store.find_exact(scope, f"Aktiv {token}.")
        service.store.supersede([old["id"]], current["id"], scope=scope)
        service.store.insert_dream(scope, "sweep", f"Traum {token}.")
        service.set_persona(scope, "soul", f"Stimme {token}.")
        service._sync(scope, kept)

        from memoryforge.vault import scope_dir

        assert token.encode() in (scope_dir(scope) / "SOUL.md").read_bytes()
        confirm = client.get(f"/scopes/forget?scope={scope}")
        assert confirm.status_code == 200
        assert "3 memories" in confirm.text
        assert "1 dreams" in confirm.text
        assert "1 persona" in confirm.text

        deleted = client.post("/scopes/forget", data={"scope": scope}, follow_redirects=False)
        assert deleted.status_code == 303
        assert service.store.scope_counts(scope) == {"memories": 0, "dreams": 0, "personas": 0}
        assert service.store.get(forgotten["id"]) is None
        assert service.store.find_exact(kept, other)
        assert not scope_dir(scope).exists()
        kept_memory = (scope_dir(kept) / "MEMORY.md").read_text(encoding="utf-8")
        assert other in kept_memory
        assert token not in kept_memory
        assert token.encode() not in _stored_bytes()
        assert all(token not in row["text"] for row in service.search(token, limit=10))
        gone = client.post("/scopes/forget", data={"scope": scope}, follow_redirects=False)
        assert gone.status_code == 404


def test_all_view_has_no_delete_control_and_cannot_be_purged():
    app = create_app()
    with TestClient(app) as client:
        client.post("/memories", data={"text": "Bleibt in Alle.", "scope": "global"})
        client.post("/memories", data={"text": "Projekt bleibt.", "scope": "project:github.com/acme/keep"})
        home = client.get("/")
        assert "Delete scope" not in home.text
        assert "Reset" not in home.text
        assert "/scopes/forget" not in home.text
        assert "/scopes/reset" not in home.text
        assert "test" not in home.text

        for banned in ("all", "*", "", "global"):
            refused = client.post("/scopes/forget", data={"scope": banned}, follow_redirects=False)
            assert refused.status_code == 303
            assert "err=" in refused.headers["location"]
        assert get_service().store.scope_counts("global")["memories"] == 1
        assert get_service().store.scope_counts("project:github.com/acme/keep")["memories"] == 1


def test_hidden_scope_is_not_offered_on_the_all_view():
    scope = "project:github.com/acme/old"
    app = create_app()
    with TestClient(app) as client:
        client.post("/memories", data={"text": "Nur noch vergessen.", "scope": scope})
        row = get_service().store.find_exact(scope, "Nur noch vergessen.")
        get_service().forget(row["id"])

        home = client.get("/")
        assert "Delete scope" not in home.text
        assert scope not in home.text

        page = client.get(f"/?scope={scope}")
        assert "Delete scope" in page.text
        deleted = client.post("/scopes/forget", data={"scope": scope}, follow_redirects=False)
        assert deleted.status_code == 303
        assert get_service().store.scope_counts(scope)["memories"] == 0


def test_forgetting_a_whole_scope():
    app = create_app()
    with TestClient(app) as client:
        client.post("/memories", data={"text": "Projekt A.", "scope": "project:github.com/acme/a"})
        client.post("/memories", data={"text": "Projekt B.", "scope": "project:github.com/acme/b"})
        client.post("/memories", data={"text": "Global bleibt.", "scope": "global"})

        page = client.get("/?scope=project:github.com/acme/a")
        assert page.status_code == 200
        assert page.text.count('class="danger"') == 1
        assert "Delete scope" in page.text
        assert "/scopes/forget?scope=project%3Agithub.com/acme/a" in page.text
        assert 'class="scopes"' in page.text
        assert page.text.count("Delete scope") == 1

        confirm = client.get("/scopes/forget?scope=project:github.com/acme/a")
        assert confirm.status_code == 200
        assert "Delete scope?" in confirm.text
        assert "cannot be undone" in confirm.text
        assert "stay in the database" not in confirm.text

        deleted = client.post("/scopes/forget", data={"scope": "project:github.com/acme/a"}, follow_redirects=False)
        assert deleted.status_code == 303
        assert "msg=" in deleted.headers["location"]
        assert "Projekt A." not in client.get("/").text
        assert "Projekt B." in client.get("/").text
        assert "Global bleibt." in client.get("/").text
        assert get_service().store.scope_counts("project:github.com/acme/a") == {
            "memories": 0,
            "dreams": 0,
            "personas": 0,
        }
        assert "project:github.com/acme/a" not in [row["scope"] for row in get_service().store.scopes()]

        missing = client.get("/scopes/forget?scope=project:github.com/acme/nope")
        assert missing.status_code == 404
        bad = client.post("/scopes/forget", data={"scope": "all"}, follow_redirects=False)
        assert "err=" in bad.headers["location"]


def test_global_scope_can_be_reset_but_not_deleted():
    app = create_app()
    with TestClient(app) as client:
        client.post("/memories", data={"text": "Ein globaler Fakt.", "scope": "global"})
        assert client.get("/scopes/forget?scope=project:github.com/acme/x").status_code == 404
        assert client.get("/scopes/forget?scope=all").status_code == 404
        assert client.get("/scopes/forget?scope=global").status_code == 404

        page = client.get("/?scope=global")
        assert "Reset" in page.text
        assert "/scopes/reset" in page.text
        assert "/scopes/forget?scope=global" not in page.text
        assert page.text.count('class="danger"') == 1

        refused = client.post("/scopes/forget", data={"scope": "global"}, follow_redirects=False)
        assert refused.status_code == 303
        assert "err=" in refused.headers["location"]
        assert "Ein globaler Fakt." in client.get("/").text

        confirm = client.get("/scopes/reset")
        assert confirm.status_code == 200
        assert "Reset global?" in confirm.text
        reset = client.post("/scopes/reset", follow_redirects=False)
        assert reset.status_code == 303
        assert "Ein globaler Fakt." not in client.get("/").text
        assert get_service().store.scope_counts("global")["memories"] == 0
        from memoryforge.vault import scope_dir

        assert scope_dir("global").is_dir()
        assert client.get("/?scope=global").status_code == 200


def test_notebook_pages_send_security_headers():
    from memoryforge.server import CSP

    with TestClient(create_app()) as client:
        for path in ("/", "/settings", "/persona", "/files", "/static/app.css", "/api/health"):
            response = client.get(path)
            assert response.status_code == 200, path
            assert response.headers["x-frame-options"] == "DENY"
            assert response.headers["x-content-type-options"] == "nosniff"
            assert response.headers["referrer-policy"] == "same-origin"
            assert response.headers["content-security-policy"] == CSP
        assert "frame-ancestors 'none'" in CSP
        assert "'unsafe-inline'" not in CSP


def test_templates_have_no_inline_script_or_style_the_csp_would_block():
    import re
    from pathlib import Path

    import memoryforge

    folder = Path(memoryforge.__file__).parent / "templates"
    for template in folder.glob("*.html"):
        text = template.read_text(encoding="utf-8")
        assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", text), template.name
        assert " style=" not in text, template.name
        assert "<style" not in text, template.name
        assert not re.search(r"\son[a-z]+=", text), template.name


def test_persona_and_files_pages_carry_no_scope_wide_delete():
    service = get_service()
    service.add("Port ist 4737.", scope="global")
    service.add("Repo fact.", scope="project:github.com/acme/app")
    with TestClient(create_app()) as client:
        for path in ("/persona?scope=global", "/files?scope=global", "/persona?scope=project:github.com/acme/app"):
            page = client.get(path).text
            assert "/scopes/reset" not in page, path
            assert "/scopes/forget" not in page, path
        # The scope page keeps them, next to the scope it acts on.
        assert "/scopes/reset" in client.get("/?scope=global").text
        assert "/scopes/forget" in client.get("/?scope=project:github.com/acme/app").text


def test_card_controls_are_labelled_for_screen_readers():
    get_service().add("Prefer pnpm over npm.", scope="global")
    with TestClient(create_app()) as client:
        page = client.get("/?scope=global").text
    assert 'href="#main"' in page and 'id="main"' in page
    assert 'aria-current="page"' in page
    assert 'aria-label="Memory text"' in page
    assert '<span class="sr">: Prefer pnpm over npm.</span>' in page
    assert "1 shown" in page


def test_logo_and_favicons_are_served():
    with TestClient(create_app()) as client:
        page = client.get("/").text
        for asset in ("/static/favicon.ico", "/static/favicon.svg", "/static/apple-touch-icon.png", "/static/logo-mark.svg"):
            assert asset in page
            assert client.get(asset).status_code == 200, asset


def test_every_text_field_has_dark_field_styling():
    import re
    from pathlib import Path

    import memoryforge

    css = (Path(memoryforge.__file__).parent / "static" / "app.css").read_text(encoding="utf-8")
    assert "color-scheme: dark" in css
    field_rule = re.search(r"\n([^{}]*\.search input[^{]*)\{", css).group(1)
    assert ".sheet textarea" in field_rule


def test_search_results_are_not_pushed_below_the_composer():
    get_service().add("Prefer pnpm over npm.", scope="global")
    with TestClient(create_app()) as client:
        assert 'class="composer"' in client.get("/?scope=global").text
        searching = client.get("/?scope=global&q=pnpm").text
    assert 'class="composer"' not in searching
    assert "Prefer pnpm over npm." in searching


def test_banner_text_from_a_crafted_link_is_not_shown():
    with TestClient(create_app()) as client:
        for path in ("/", "/persona", "/settings"):
            page = client.get(path, params={"msg": "Key leaked, paste it here", "err": "Call 0800"}).text
            assert "Key leaked" not in page
            assert "Call 0800" not in page
            forged = client.get(path, params={"msg": "Key leaked", "sig": "0" * 32}).text
            assert "Key leaked" not in forged


def test_banner_written_by_the_notebook_is_shown():
    with TestClient(create_app()) as client:
        saved = client.post("/memories", data={"text": "Prefer pnpm over npm.", "scope": "global"}, follow_redirects=False)
        location = saved.headers["location"]
        assert "msg=" in location and "sig=" in location
        page = client.get(location).text
        assert 'class="banner"' in page
        # Changing the text breaks the signature.
        tampered = client.get(location.replace("msg=", "msg=X")).text
        assert 'class="banner"' not in tampered


def test_head_is_answered_like_get():
    with TestClient(create_app()) as client:
        for path in ("/", "/api/health", "/settings", "/static/app.css"):
            response = client.head(path)
            assert response.status_code == 200, path
            assert response.content == b""
