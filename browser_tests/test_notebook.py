"""Browser checks for the packaged notebook using an isolated loopback server."""

import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlencode

import httpx
import pytest
from playwright.sync_api import expect, sync_playwright

SCOPE = "project:github.com/example/" + "long-project-name-" * 5 + "notebook"
NOTE = "Release checklist uses synthetic data."
AXE_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]


@pytest.fixture
def notebook(tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    env = {
        **os.environ,
        "MEMORYFORGE_CONFIG_DIR": str(tmp_path / "config"),
        "MEMORYFORGE_DATA_DIR": str(tmp_path / "data"),
        "MEMORYFORGE_EMBED": "hash",
    }
    env.pop("MEMORYFORGE_DEMO", None)
    with subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "memoryforge.server:create_app", "--factory", "--port", str(port)],
        env=env,
    ) as server:
        try:
            for _ in range(100):
                if server.poll() is not None:
                    pytest.fail("Notebook exited before becoming ready")
                try:
                    if httpx.get(f"{url}/api/health", timeout=0.25).is_success:
                        break
                except httpx.RequestError:
                    time.sleep(0.05)
            else:
                pytest.fail("Notebook did not become ready")
            response = httpx.post(f"{url}/api/memories", json={"scope": SCOPE, "text": NOTE})
            response.raise_for_status()
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "memoryforge",
                    "skill",
                    "suggest",
                    "report",
                    "--scope",
                    SCOPE,
                    "--step",
                    "Read totals",
                    "--check",
                    "Check amounts",
                ],
                env=env,
                check=True,
            )
            yield url
        finally:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()


@pytest.fixture
def chromium():
    with sync_playwright() as playwright, playwright.chromium.launch() as browser:
        yield browser


@pytest.mark.parametrize(
    ("width", "theme", "language"),
    [(320, "dark", "de"), (320, "light", "en"), (1280, "dark", "en"), (1280, "light", "de")],
)
def test_layout_and_accessibility(chromium, notebook, width, theme, language):
    context = chromium.new_context(viewport={"width": width, "height": 850}, color_scheme=theme)
    try:
        page = context.new_page()
        page.set_default_timeout(5000)
        page.route("**/api/models", lambda route: route.fulfill(json={"models": []}))
        context.request.post(f"{notebook}/settings", form={"lang": language})
        query = urlencode({"scope": SCOPE})
        routes = {
            "notebook": f"/?{query}",
            "search": f"/?{query}&q=release",
            "persona": f"/persona?{query}",
            "files": f"/files?{query}",
            "settings": "/settings",
            "confirm": f"/scopes/forget?{query}",
            "skills": f"/skills?{query}&slug=report&version=1",
        }
        for name, path in routes.items():
            assert page.goto(notebook + path).ok
            expect(page.locator("html")).to_have_attribute("lang", language)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            assert page.evaluate("getComputedStyle(document.documentElement).colorScheme") == theme
            if name == "skills":
                expect(page.locator("h2[autofocus]")).to_be_focused()
            elif name == "confirm":
                expect(page.locator("h1")).to_be_focused()
            else:
                page.keyboard.press("Tab")
                expect(page.locator(".skip")).to_be_focused()
                page.keyboard.press("Enter")
                expect(page.locator("main")).to_be_focused()
            axe = os.getenv("MEMORYFORGE_AXE_JS")
            if axe:
                page.evaluate(Path(axe).read_text(encoding="utf-8"))
                violations = page.evaluate(
                    "async tags => (await axe.run({runOnly: {type: 'tag', values: tags}})).violations",
                    AXE_TAGS,
                )
                assert not violations, (
                    name,
                    [(item["id"], [n["target"] for n in item["nodes"]]) for item in violations],
                )
            output = os.getenv("MEMORYFORGE_SCREENSHOTS")
            if output and name in {"notebook", "search", "settings"}:
                page.evaluate("window.scrollTo(0, 0)")
                folder = Path(output)
                folder.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=folder / f"{name}-{width}-{theme}.png", full_page=True)
            page.evaluate("document.documentElement.style.fontSize = '200%'")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, "200% text")
    finally:
        context.close()


def test_notebook_without_javascript(chromium, notebook):
    context = chromium.new_context(java_script_enabled=False, accept_downloads=True)
    try:
        page = context.new_page()
        page.set_default_timeout(5000)
        query = urlencode({"scope": SCOPE})
        page.goto(f"{notebook}/?{query}")
        page.locator(".composer textarea").fill("   ")
        page.get_by_role("button", name="Remember", exact=True).click()
        expect(page.get_by_role("alert")).to_have_text("Empty text.")
        expect(page.locator(".composer textarea")).to_be_focused()
        page.locator(".composer textarea").fill("A second synthetic memory.")
        page.get_by_role("button", name="Remember", exact=True).click()
        expect(page.locator(".card .body").get_by_text("A second synthetic memory.", exact=True)).to_be_visible()
        card = page.locator(".card").filter(has_text="A second synthetic memory.")
        card.get_by_role("button", name=re.compile(r"^Pin\b")).click()
        expect(card.get_by_role("button", name=re.compile(r"^Unpin\b"))).to_be_visible()
        card.locator("summary").click()
        card.locator("textarea").fill("An edited synthetic memory.")
        card.get_by_role("button", name="Save", exact=True).click()
        page.locator("#q").fill("edited synthetic")
        page.get_by_role("button", name="Search", exact=True).click()
        expect(page.locator(".card .body").get_by_text("An edited synthetic memory.", exact=True)).to_be_visible()

        page.goto(f"{notebook}/persona?{query}")
        page.locator("#soul").fill("Keep examples synthetic.")
        page.get_by_role("button", name="Save persona", exact=True).click()
        expect(page.locator("#soul")).to_have_value("Keep examples synthetic.")
        page.goto(f"{notebook}/files?{query}&file=soul")
        expect(page.locator(".file-view")).to_contain_text("Keep examples synthetic.")

        page.goto(f"{notebook}/settings")
        with page.expect_download() as downloaded:
            page.get_by_role("button", name="Backup without key", exact=True).click()
        assert downloaded.value.suggested_filename == "memoryforge-backup.zip"

        page.goto(f"{notebook}/?{query}")
        page.locator(".card").filter(has_text="An edited synthetic memory.").get_by_role("link", name="Forget").click()
        expect(page.get_by_role("heading", name="Forget?")).to_be_visible()
        page.get_by_role("button", name="Forget", exact=True).click()
        expect(page.locator(".card .body").get_by_text("An edited synthetic memory.", exact=True)).to_have_count(0)
    finally:
        context.close()


def test_model_response_after_provider_switch(chromium, notebook):
    page = chromium.new_page()
    pending = []
    try:
        page.route("**/api/models", lambda route: pending.append(route))
        page.goto(f"{notebook}/settings")
        with page.expect_request("**/api/models"):
            page.locator("#provider").select_option("openrouter")
        expect(page.locator("#models-status")).to_contain_text("Loading")
        page.locator("#provider").select_option("deepseek")
        expect(page.locator("#models-status")).to_contain_text("Add an API key")
        assert pending
        with page.expect_response("**/api/models") as response:
            pending[0].fulfill(json={"models": [{"id": "stale-model"}]})
        response.value.finished()
        page.wait_for_load_state("networkidle")
        expect(page.locator("#models-status")).to_contain_text("Add an API key")
        expect(page.locator('#model_choice option[value="stale-model"]')).to_have_count(0)
    finally:
        page.close()


def test_cli_mcp_and_notebook_share_scopes(notebook, tmp_path):
    import asyncio

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.client.streamable_http import streamable_http_client

    env = {
        **os.environ,
        "MEMORYFORGE_CONFIG_DIR": str(tmp_path / "config"),
        "MEMORYFORGE_DATA_DIR": str(tmp_path / "data"),
        "MEMORYFORGE_EMBED": "hash",
    }
    subprocess.run(
        [sys.executable, "-m", "memoryforge", "add", "A global synthetic preference.", "--scope", "global"],
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )

    async def check_tools():
        async with (
            stdio_client(StdioServerParameters(command=sys.executable, args=["-m", "memoryforge", "mcp"], env=env)) as (
                read,
                write,
            ),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            result = await session.call_tool("memory_list", {"scope": SCOPE})
            assert not result.is_error and NOTE in result.content[0].text
            result = await session.call_tool("memory_list", {"scope": "global"})
            assert not result.is_error and "A global synthetic preference." in result.content[0].text

        async with streamable_http_client(f"{notebook}/mcp") as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool("memory_list", {"scope": SCOPE})
            assert not result.is_error and NOTE in result.content[0].text
            result = await session.call_tool("memory_list", {"scope": "global"})
            assert not result.is_error and "A global synthetic preference." in result.content[0].text

    asyncio.run(asyncio.wait_for(check_tools(), timeout=12))
    response = httpx.get(f"{notebook}/", params={"scope": SCOPE, "include_global": "1"})
    response.raise_for_status()
    assert NOTE in response.text and "A global synthetic preference." in response.text


@pytest.mark.parametrize("language,button", [("de", "Freigeben"), ("en", "Approve")])
def test_review_without_javascript(chromium, notebook, language, button):
    context = chromium.new_context(java_script_enabled=False, viewport={"width": 320, "height": 820})
    try:
        page = context.new_page()
        page.set_default_timeout(5000)
        context.request.post(f"{notebook}/settings", form={"lang": language})
        query = urlencode({"scope": SCOPE, "slug": "report", "version": 1})
        page.goto(f"{notebook}/skills?{query}")
        page.locator("input[name=reason]").fill("Verified")
        page.get_by_role("button", name=button, exact=True).click()
        expect(page.locator("article .hint")).to_contain_text("Aktiv" if language == "de" else "Active")
    finally:
        context.close()
