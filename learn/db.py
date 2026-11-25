"""SQLite schema and read queries (FTS5 over paragraph records)."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from . import config
from .normalize import fts_and, fts_or, window

SCHEMA_VERSION = config.SCHEMA_VERSION

DDL = """

CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE sources (
    id TEXT PRIMARY KEY,
    topic TEXT NOT NULL,
    topics TEXT,
    course TEXT,
    course_code TEXT,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    path TEXT NOT NULL,
    sha256 TEXT,
    pages INTEGER,
    extraction TEXT,
    quality TEXT,
    page_labels TEXT,
    ingested_at REAL
);

CREATE TABLE passages (
    id INTEGER PRIMARY KEY,
    source_id TEXT NOT NULL,
    page INTEGER NOT NULL,
    page_label TEXT,
    section TEXT,
    para INTEGER,
    kind TEXT,
    display TEXT NOT NULL,
    search TEXT NOT NULL
);

CREATE VIRTUAL TABLE passages_fts USING fts5(
    search, content='passages', content_rowid='id',
    tokenize="unicode61 remove_diacritics 2"
);

CREATE TRIGGER passages_ai AFTER INSERT ON passages BEGIN
    INSERT INTO passages_fts(rowid, search) VALUES (new.id, new.search);
END;
CREATE TRIGGER passages_ad AFTER DELETE ON passages BEGIN
    INSERT INTO passages_fts(passages_fts, rowid, search) VALUES ('delete', old.id, old.search);
END;
CREATE TRIGGER passages_au AFTER UPDATE ON passages BEGIN
    INSERT INTO passages_fts(passages_fts, rowid, search) VALUES ('delete', old.id, old.search);
    INSERT INTO passages_fts(rowid, search) VALUES (new.id, new.search);
END;

CREATE INDEX idx_passages_source ON passages(source_id, page);
CREATE INDEX idx_sources_sha ON sources(sha256);

CREATE TABLE exercises (
    rid INTEGER PRIMARY KEY,
    id TEXT UNIQUE NOT NULL,
    source_id TEXT,
    topic TEXT,
    course TEXT,
    sheet INTEGER,
    number TEXT,
    origin TEXT,
    statement TEXT NOT NULL,
    display TEXT,
    page INTEGER,
    page_label TEXT,
    section TEXT
);

CREATE VIRTUAL TABLE exercises_fts USING fts5(
    statement, content='exercises', content_rowid='rid',
    tokenize="unicode61 remove_diacritics 2"
);

CREATE TRIGGER exercises_ai AFTER INSERT ON exercises BEGIN
    INSERT INTO exercises_fts(rowid, statement) VALUES (new.rid, new.statement);
END;
CREATE TRIGGER exercises_ad AFTER DELETE ON exercises BEGIN
    INSERT INTO exercises_fts(exercises_fts, rowid, statement) VALUES ('delete', old.rid, old.statement);
END;
CREATE TRIGGER exercises_au AFTER UPDATE ON exercises BEGIN
    INSERT INTO exercises_fts(exercises_fts, rowid, statement) VALUES ('delete', old.rid, old.statement);
    INSERT INTO exercises_fts(rowid, statement) VALUES (new.rid, new.statement);
END;

CREATE TABLE solutions (
    id INTEGER PRIMARY KEY,
    exercise_id TEXT NOT NULL,
    level TEXT NOT NULL,
    text TEXT NOT NULL,
    origin TEXT,
    created_at REAL
);
"""


def connect(path: Path | None = None, readonly: bool = True) -> sqlite3.Connection:
    path = path or config.DB_PATH
    if readonly:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    else:
        con = sqlite3.connect(path, timeout=30)
    con.row_factory = sqlite3.Row
    return con


def create(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(DDL)
    con.execute("INSERT INTO meta(key, value) VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
    return con


def schema_version(path: Path | None = None) -> int:
    path = path or config.DB_PATH
    try:
        con = connect(path)
        row = con.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        con.close()
        return int(row["value"]) if row else 0
    except Exception:
        return 0


@dataclass
class Hit:
    source_id: str
    title: str
    topic: str
    course: str | None
    page: int
    page_label: str
    section: str | None
    kind: str
    text: str
    score: float


def _filters(scope: str | None, value: str | None) -> tuple[str, list]:
    if scope in ("source", "course") and value:
        col = {"source": "s.id", "course": "s.course"}[scope]
        return f" AND {col} = ?", [value]
    if scope == "topic" and value:
        # a folder topic, or a tag on a course that merely touches this subject
        return (" AND (s.topic = ? OR ',' || COALESCE(s.topics,'') || ',' LIKE ?)",
                [value, f"%,{value},%"])
    return "", []


def search(query: str, scope: str | None = None, value: str | None = None, limit: int = 8) -> list[Hit]:
    con = connect()
    where, params = _filters(scope, value)
    sql = f"""
        SELECT p.source_id, s.title, s.topic, s.course, p.page, p.page_label,
               p.section, p.kind, p.display, bm25(passages_fts) AS score
        FROM passages_fts
        JOIN passages p ON p.id = passages_fts.rowid
        JOIN sources s ON s.id = p.source_id
        WHERE passages_fts MATCH ? {where}
        ORDER BY score LIMIT ?
    """
    hits: list[Hit] = []
    for q in (fts_and(query), fts_or(query)):
        if not q:
            break
        try:
            rows = con.execute(sql, [q, *params, limit]).fetchall()
        except sqlite3.OperationalError:
            rows = []
        for r in rows:
            hits.append(
                Hit(
                    source_id=r["source_id"],
                    title=r["title"],
                    topic=r["topic"],
                    course=r["course"],
                    page=r["page"],
                    page_label=r["page_label"] or str(r["page"]),
                    section=r["section"],
                    kind=r["kind"],
                    text=window(r["display"], query),
                    score=round(-r["score"], 4),
                )
            )
        if hits:
            break
    con.close()
    return hits[:limit]


def all_passages(scope: str | None = None, value: str | None = None) -> list[sqlite3.Row]:
    con = connect()
    where, params = _filters(scope, value)
    rows = con.execute(
        f"""SELECT p.*, s.title FROM passages p JOIN sources s ON s.id = p.source_id
            WHERE p.kind != 'heading' {where}""",
        params,
    ).fetchall()
    con.close()
    return rows


def page(source_id: str, page: int) -> list[sqlite3.Row]:
    con = connect()
    rows = con.execute(
        "SELECT * FROM passages WHERE source_id=? AND page=? ORDER BY para", (source_id, page)
    ).fetchall()
    con.close()
    return rows


def source(source_id: str) -> sqlite3.Row | None:
    con = connect()
    row = con.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
    con.close()
    return row


def sources() -> list[sqlite3.Row]:
    con = connect()
    rows = con.execute("SELECT * FROM sources ORDER BY topic, course, title").fetchall()
    con.close()
    return rows


def page_labels(source_id: str) -> dict[str, str]:
    row = source(source_id)
    if not row:
        return {}
    try:
        return json.loads(row["page_labels"] or "{}")
    except Exception:
        return {}


def resolve_page(source_id: str, label_or_page: str | int) -> int | None:
    """Accept a printed label ("107") or a pdf page, return the pdf page."""
    labels = page_labels(source_id)
    want = str(label_or_page).strip()
    for p, lab in labels.items():
        if lab == want:
            return int(p)
    try:
        return int(want)
    except ValueError:
        return None


def exercises(course: str | None = None, topic: str | None = None, sheet: int | None = None,
              query: str | None = None, limit: int = 60) -> list[sqlite3.Row]:
    con = connect()
    conds, params = [], []
    if course:
        conds.append("e.course = ?")
        params.append(course)
    if topic:
        conds.append("e.topic = ?")
        params.append(topic)
    if sheet is not None:
        conds.append("e.sheet = ?")
        params.append(sheet)

    if query:
        q = fts_and(query)
        if not q:
            con.close()
            return []
        sql = (
            "SELECT e.* FROM exercises_fts f JOIN exercises e ON e.rid = f.rowid "
            "WHERE f.exercises_fts MATCH ?"
        )
        args: list = [q]
        for c in conds:
            sql += " AND " + c.replace("e.", "e.", 1)
        args += params
        sql += " ORDER BY bm25(exercises_fts) LIMIT ?"
        args.append(limit)
    else:
        sql = "SELECT e.* FROM exercises e"
        if conds:
            sql += " WHERE " + " AND ".join(conds)
        sql += " ORDER BY e.topic, e.course, e.sheet, e.number LIMIT ?"
        args = params + [limit]
    rows = con.execute(sql, args).fetchall()
    con.close()
    return rows


def exercise(exercise_id: str) -> sqlite3.Row | None:
    con = connect()
    row = con.execute("SELECT * FROM exercises WHERE id=?", (exercise_id,)).fetchone()
    con.close()
    return row


def sealed_solution(exercise_id: str, level: str) -> sqlite3.Row | None:
    con = connect()
    row = con.execute(
        "SELECT * FROM solutions WHERE exercise_id=? AND (level=? OR level='full') ORDER BY level='full' LIMIT 1",
        (exercise_id, level),
    ).fetchone()
    con.close()
    return row


def stats() -> dict:
    con = connect()
    out = {
        "sources": con.execute("SELECT COUNT(*) c FROM sources").fetchone()["c"],
        "pages": con.execute("SELECT COALESCE(SUM(pages),0) c FROM sources").fetchone()["c"],
        "passages": con.execute("SELECT COUNT(*) c FROM passages").fetchone()["c"],
        "exercises": con.execute("SELECT COUNT(*) c FROM exercises").fetchone()["c"],
        "topics": [r["topic"] for r in con.execute("SELECT DISTINCT topic FROM sources ORDER BY 1")],
    }
    con.close()
    return out
