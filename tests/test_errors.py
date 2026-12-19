"""Error handling: broken sources fail closed with clear messages; the API never leaks internals."""
import json

import pytest
from fastapi.testclient import TestClient

from app import api
from app.ingestion.loaders import LoaderError, load_markdown, load_sql, load_wiki

ENG = {"X-API-Key": "demo-engineer-key"}


# --- ingestion ------------------------------------------------------------------------------

def test_missing_documents_folder(tmp_path):
    with pytest.raises(LoaderError, match="documents folder not found"):
        load_markdown(tmp_path / "missing")


def test_markdown_without_front_matter(tmp_path):
    (tmp_path / "a.md").write_text("# Title\nno metadata", encoding="utf-8")
    with pytest.raises(LoaderError, match="missing YAML front matter"):
        load_markdown(tmp_path)


def test_markdown_with_broken_yaml(tmp_path):
    (tmp_path / "a.md").write_text("---\nallowed_roles: [hr\n---\nbody", encoding="utf-8")
    with pytest.raises(LoaderError, match="invalid YAML front matter"):
        load_markdown(tmp_path)


def test_wiki_missing_file(tmp_path):
    with pytest.raises(LoaderError, match="source file not found"):
        load_wiki(tmp_path / "pages.json")


def test_wiki_invalid_json_reports_line(tmp_path):
    f = tmp_path / "pages.json"
    f.write_text('[\n{"id": "x",\n}', encoding="utf-8")
    with pytest.raises(LoaderError, match="invalid JSON at line"):
        load_wiki(f)


def test_wiki_page_missing_field(tmp_path):
    f = tmp_path / "pages.json"
    f.write_text(json.dumps([{"id": "x", "title": "t", "body": "b", "allowed_roles": ["all"]}]), encoding="utf-8")
    with pytest.raises(LoaderError, match="missing the field 'space'"):
        load_wiki(f)


def test_wiki_page_without_acl_fails_closed(tmp_path):
    f = tmp_path / "pages.json"
    f.write_text(json.dumps([{"id": "x", "title": "t", "body": "b", "space": "s"}]), encoding="utf-8")
    with pytest.raises(LoaderError, match="allowed_roles is missing"):
        load_wiki(f)


def test_sql_view_with_bad_query(tmp_path):
    seed = tmp_path / "seed.sql"
    seed.write_text("CREATE TABLE t (id INTEGER); INSERT INTO t VALUES (1);", encoding="utf-8")
    views = tmp_path / "views.yaml"
    views.write_text("views:\n  - name: v\n    allowed_roles: [all]\n    query: SELECT nope FROM t\n"
                     "    title: 'x'\n    template: 'y'\n", encoding="utf-8")
    with pytest.raises(LoaderError, match="SQL view 'v' failed"):
        load_sql(seed, views)


def test_sql_seed_with_syntax_error(tmp_path):
    seed = tmp_path / "seed.sql"
    seed.write_text("CREATE TABLE (", encoding="utf-8")
    views = tmp_path / "views.yaml"
    views.write_text("views: []\n", encoding="utf-8")
    with pytest.raises(LoaderError, match="SQL source could not be loaded"):
        load_sql(seed, views)


# --- API ------------------------------------------------------------------------------------

class _ExplodingRAG:
    def answer(self, question, user):
        raise RuntimeError("database password is hunter2")  # must never reach the client


def test_unhandled_error_returns_clean_500(monkeypatch):
    monkeypatch.setattr(api, "get_rag", lambda: _ExplodingRAG())
    client = TestClient(api.app, raise_server_exceptions=False)
    r = client.post("/ask", json={"question": "anything"}, headers=ENG)
    assert r.status_code == 500
    body = r.json()
    assert body["detail"] == "Internal server error" and body["request_id"]
    assert "hunter2" not in r.text and "Traceback" not in r.text
    assert r.headers["X-Request-ID"] == body["request_id"]


def test_request_id_is_generated_and_echoed():
    client = TestClient(api.app)
    generated = client.get("/health").headers["X-Request-ID"]
    assert len(generated) == 16
    assert client.get("/health", headers={"X-Request-ID": "trace-123"}).headers["X-Request-ID"] == "trace-123"


@pytest.mark.parametrize("payload", [{}, {"question": 42}, {"question": "x" * 2001}])
def test_malformed_requests_get_422(payload):
    r = TestClient(api.app).post("/ask", json=payload, headers=ENG)
    assert r.status_code == 422 and "detail" in r.json()


def test_question_over_guard_limit_is_blocked_not_crashed():
    r = TestClient(api.app).post("/ask", json={"question": "leave " * 300}, headers=ENG)
    assert r.status_code == 200 and r.json()["block_reason"] == "question_too_long"
