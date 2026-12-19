"""Load documents from the three sources: Markdown files, a wiki export and a SQL database.

Every loader attaches access metadata (allowed_roles, classification) at the source, so
governance travels with the data rather than being bolted on later.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import yaml

from app.models import Document


class LoaderError(ValueError):
    pass


def _require_roles(doc_id: str, roles) -> list[str]:
    if not roles or not isinstance(roles, list):
        # Fail closed: a document without an ACL is a configuration bug, not public data.
        raise LoaderError(f"{doc_id}: allowed_roles is missing or empty")
    return [str(r) for r in roles]


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise LoaderError(f"source file not found: {path}") from None


def load_markdown(folder: Path) -> list[Document]:
    if not folder.is_dir():
        raise LoaderError(f"documents folder not found: {folder}")
    docs = []
    for path in sorted(folder.glob("*.md")):
        raw = _read(path)
        if not raw.startswith("---") or raw.count("---") < 2:
            raise LoaderError(f"{path.name}: missing YAML front matter")
        _, meta_raw, body = raw.split("---", 2)
        try:
            meta = yaml.safe_load(meta_raw) or {}
        except yaml.YAMLError as exc:
            raise LoaderError(f"{path.name}: invalid YAML front matter ({exc})") from exc
        doc_id = meta.get("id") or path.stem
        docs.append(
            Document(
                id=doc_id,
                source="docs",
                title=meta.get("title", path.stem),
                text=body.strip(),
                allowed_roles=_require_roles(doc_id, meta.get("allowed_roles")),
                classification=meta.get("classification", "internal"),
                uri=f"docs/{path.name}",
            )
        )
    return docs


def load_wiki(path: Path) -> list[Document]:
    try:
        pages = json.loads(_read(path))
    except json.JSONDecodeError as exc:
        raise LoaderError(f"{path.name}: invalid JSON at line {exc.lineno} ({exc.msg})") from exc
    try:
        return _wiki_documents(pages)
    except KeyError as exc:
        raise LoaderError(f"{path.name}: a wiki page is missing the field {exc}") from exc


def _wiki_documents(pages: list[dict]) -> list[Document]:
    return [
        Document(
            id=p["id"],
            source="wiki",
            title=p["title"],
            text=p["body"],
            allowed_roles=_require_roles(p["id"], p.get("allowed_roles")),
            classification=p.get("classification", "internal"),
            uri=f"wiki/{p['space']}/{p['id']}",
        )
        for p in pages
    ]


def load_sql(seed_sql: Path, views_yaml: Path) -> list[Document]:
    """Turn each configured SQL view into one document per row.

    The views decide which columns are exposed to which roles (column-level security);
    the LLM never writes SQL, so there is no text-to-SQL injection surface.
    """
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(_read(seed_sql))
        views = yaml.safe_load(_read(views_yaml))["views"]
    except (sqlite3.Error, yaml.YAMLError, KeyError, TypeError) as exc:
        conn.close()
        raise LoaderError(f"SQL source could not be loaded: {exc}") from exc
    docs = []
    for view in views:
        roles = _require_roles(view["name"], view.get("allowed_roles"))
        try:
            rows = conn.execute(view["query"]).fetchall()
        except sqlite3.Error as exc:
            conn.close()
            raise LoaderError(f"SQL view {view['name']!r} failed: {exc}") from exc
        for row in rows:
            values = {k: ("n/a" if row[k] is None else row[k]) for k in row.keys()}
            docs.append(
                Document(
                    id=f"sql-{view['name']}-{values['id']}",
                    source="sql",
                    title=view["title"].format(**values),
                    text=view["template"].format(**values).strip(),
                    allowed_roles=roles,
                    classification=view.get("classification", "internal"),
                    uri=f"sql/{view['name']}/{values['id']}",
                )
            )
    conn.close()
    return docs


def load_all(data_dir: Path) -> list[Document]:
    return (
        load_markdown(data_dir / "docs")
        + load_wiki(data_dir / "wiki" / "pages.json")
        + load_sql(data_dir / "sql" / "seed.sql", data_dir / "sql" / "sources.yaml")
    )
