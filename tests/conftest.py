"""Shared fixtures: one SQLite database, one live Uvicorn server, one browser."""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
import uuid
from pathlib import Path

import httpx
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

CHECKS_DIR = REPO_ROOT / "docs" / "checks"
SHOTS_DIR = REPO_ROOT / "docs" / "screenshots"

MEASURED: dict[str, object] = {}


def record(key: str, value) -> None:
    """Collect a number that the run actually measured (written out at the end)."""
    MEASURED[key] = value


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="session")
def database_url(tmp_path_factory) -> str:
    """A throwaway SQLite file for the whole run, plus schema creation."""
    folder = tmp_path_factory.mktemp("loop1-db")
    url = "sqlite:///" + (folder / "loop1.db").as_posix()
    os.environ["DATABASE_URL"] = url
    from backend import db

    db.configure(url)
    db.create_all()
    return url


@pytest.fixture(scope="session")
def base_url(database_url) -> str:
    """Start the stub ASGI app on an ephemeral port for the whole session."""
    import uvicorn

    from backend.app import create_app

    port = free_port()
    config = uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 30
    while time.time() < deadline:
        if server.started:
            break
        time.sleep(0.05)
    if not server.started:
        pytest.fail("stub server did not start")
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture()
def org_id() -> str:
    """Every test gets its own tenant, so nothing leaks between cases."""
    return "org-" + uuid.uuid4().hex[:12]


@pytest.fixture()
def api(base_url, org_id) -> httpx.Client:
    with httpx.Client(base_url=base_url, timeout=20.0, params={"org_id": org_id}) as client:
        yield client


@pytest.fixture(scope="session")
def browser(database_url):
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as running:
        instance = running.chromium.launch(headless=True)
        yield instance
        instance.close()


@pytest.fixture()
def page(browser):
    context = browser.new_context(viewport={"width": 1440, "height": 960}, locale="zh-CN")
    tab = context.new_page()
    yield tab
    context.close()


@pytest.fixture()
def shot(page):
    """Save a screenshot next to the evidence folder, named after the caller."""

    def capture(name: str):
        SHOTS_DIR.mkdir(parents=True, exist_ok=True)
        target = SHOTS_DIR / f"{name}.png"
        page.screenshot(path=str(target), full_page=True)
        record(f"screenshot::{name}", target.stat().st_size)
        return target

    return capture


def pytest_sessionfinish(session, exitstatus):
    CHECKS_DIR.mkdir(parents=True, exist_ok=True)
    payload = {"exitstatus": exitstatus, "measured": MEASURED}
    (CHECKS_DIR / "assertions.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
