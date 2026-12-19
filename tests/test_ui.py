"""Static checks on the single-file web UI (app/static/index.html).

The UI has no build step and no JavaScript test runner. These tests stop
it from drifting away from the backend contract it depends on.
"""
import inspect
import re
from pathlib import Path

from fastapi.testclient import TestClient

from app import api
from app.governance import guardrails
from app.rag import BLOCKED_MESSAGES

UI = Path(api.__file__).parent / "static" / "index.html"
HTML = UI.read_text(encoding="utf-8")


def _js_object_keys(name: str) -> set[str]:
    """Return the top-level keys of `const NAME = { key: ..., }` in the page script."""
    body = re.search(rf"const {name} = \{{(.*?)\n\}};", HTML, re.S)
    assert body, f"{name} not found in index.html"
    return set(re.findall(r"^\s{2}(\w+):", body.group(1), re.M))


def test_ui_served_with_title():
    r = TestClient(api.app).get("/")
    assert r.status_code == 200
    assert "<title>RoleRAG" in r.text


def test_ui_is_self_contained():
    """No CDN scripts, stylesheets or web fonts, so the demo also runs offline."""
    assert not re.search(r'<script[^>]+src=', HTML)
    assert not re.search(r'<link[^>]+rel="stylesheet"', HTML)
    assert "@import" not in HTML
    assert not re.search(r'(?:src|href)="https?://', HTML)


def test_ui_labels_every_guardrail_reason():
    """Each block_reason the backend can return has a human-readable label in the UI."""
    source = inspect.getsource(guardrails)
    backend = set(re.findall(r'GuardResult\(False, "(\w+)"\)', source))
    backend |= set(re.findall(r'reason="(\w+)"', source))
    assert backend, "no reasons parsed from guardrails.py"
    assert backend <= _js_object_keys("REASONS")


def test_ui_input_stage_matches_backend():
    """The inspector decides input vs output stage from the same set as the metrics do."""
    found = re.search(r"const INPUT_BLOCKS = new Set\(\[(.*?)\]\)", HTML)
    assert found
    assert set(re.findall(r'"(\w+)"', found.group(1))) == set(BLOCKED_MESSAGES)


def test_ui_uses_only_existing_endpoints():
    paths = {route.path for route in api.app.routes}
    used = set(re.findall(r'(?:api|fetch)\("(/[\w-]*)"', HTML))
    assert used, "no API calls found in index.html"
    assert used <= paths


def test_ui_escapes_server_text():
    """Server text is inserted through esc() so documents can't inject markup."""
    assert "const esc =" in HTML
    for field in ("a.answer", "c.title", "c.snippet", "r.chunk.title", "t.question"):
        assert f"${{{field}}}" not in HTML, f"{field} is interpolated without esc()"
