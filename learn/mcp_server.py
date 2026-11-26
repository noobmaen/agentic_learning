"""MCP server (stdio). Read-only retrieval plus the consent-gated unlock."""

from __future__ import annotations

import json
from pathlib import Path

from mcp.server.mcpserver import Context, Image, MCPServer

from . import config, db, extract, ingest, normalize, quality as quality_mod, tools

server = MCPServer(
    "learn",
    instructions=(
        "Grounded study corpus. Search before asserting anything about the sources. "
        "Quote verbatim prose only after verify_quote, cite as [source p.PAGE §section], "
        "and write all mathematics in LaTeX ($...$ / $$...$$). Never reveal an exercise "
        "solution without a successful unlock_solution call in this session."
    ),
)


def _session(ctx: Context | None) -> str | None:
    if ctx is None:
        return None
    try:
        meta = getattr(ctx.request_context, "meta", None) or {}
        for key in ("ai.opencode/sessionID", "ai.opencode/sessionid"):
            if key in meta:
                return str(meta[key])
        params = getattr(ctx.request_context, "params", None)
        meta = getattr(params, "meta", None) or {}
        for key in ("ai.opencode/sessionID", "ai.opencode/sessionid"):
            if key in meta:
                return str(meta[key])
    except Exception:
        return None
    return None


@server.tool(description="Inventory of indexed sources: ids, titles, pages, quality flags.")
def list_sources() -> str:
    return tools.list_sources()


@server.tool(description="BM25 search over the corpus. scope: all|topic|course|source with a matching value.")
def search(query: str, scope: str = "all", value: str | None = None, limit: int = 8) -> str:
    return tools.search(query, scope=scope, value=value, limit=limit)


@server.tool(description="Locate a specific near-verbatim statement and return exact text, page, section.")
def find_statement(quote: str, scope: str = "all", value: str | None = None, limit: int = 5) -> str:
    return tools.find_statement(quote, scope=scope, value=value, limit=limit)


@server.tool(description="Check whether a quote is verbatim, near-verbatim, or absent before citing it.")
def verify_quote(quote: str, source_id: str | None = None) -> str:
    return tools.verify_quote(quote, source_id=source_id)


@server.tool(description="Full indexed text of one page (accepts printed page label or pdf page).")
def read_page(source_id: str, page: str) -> str:
    return tools.read_page(source_id, page)


@server.tool(description="Render a page as an image to read formulas or diagrams visually.")
def render_page(source_id: str, page: str) -> Image:
    path = tools.render_page(source_id, page)
    return Image(path=path)


@server.tool(description="Exercises for a course/sheet, with practice state. Never includes solutions.")
def list_exercises(course: str | None = None, topic: str | None = None,
                   sheet: int | None = None, query: str | None = None) -> str:
    return tools.list_exercises(course=course, topic=topic, sheet=sheet, query=query)


@server.tool(description="Full text of one exercise statement and its attempt/unlock history.")
def get_exercise(exercise_id: str) -> str:
    return tools.get_exercise(exercise_id)


@server.tool(description="Record a graded attempt (pass|gap|fail) with notes; does not change solved state.")
def log_attempt(exercise_id: str, verdict: str, notes: str = "") -> str:
    return tools.log_attempt(exercise_id, verdict, notes)


@server.tool(description="Mark an exercise unseen|attempted|solved|spoiled. Use after the student confirms.")
def set_exercise_state(exercise_id: str, state: str) -> str:
    return tools.set_exercise_state(exercise_id, state)


@server.tool(
    description=(
        "Consent-gated: reveal solution material (level sketch|full) for an exercise. "
        "OpenCode asks the user to approve every call. Only unlock when the student asks for it."
    )
)
def unlock_solution(exercise_id: str, level: str = "full", ctx: Context | None = None) -> str:
    return tools.unlock_solution(exercise_id, level=level, session=_session(ctx))


@server.tool(description="Recall cards that are due today.")
def cards_due(limit: int = 10, topic: str | None = None) -> str:
    return tools.cards_due(limit=limit, topic=topic)


@server.tool(description="Store a recall card. Include the citation in ref.")
def card_add(question: str, answer: str, ref: str = "", topic: str = "") -> str:
    return tools.card_add(question, answer, ref=ref, topic=topic)


@server.tool(description="Grade a recall card: 0 again, 1 hard, 2 good, 3 easy.")
def card_review(card_id: str, grade: int) -> str:
    return tools.card_review(card_id, grade)


@server.tool(description="Record something not yet understood: a confusing theorem, section or step.")
def gap_add(title: str, question: str = "", source_id: str = "", page: str = "",
            section: str = "", quote: str = "", topic: str = "", course: str = "") -> str:
    return tools.gap_add(title, question=question, source_id=source_id, page=page,
                         section=section, quote=quote, topic=topic, course=course)


@server.tool(description="Open gaps (things not yet understood), oldest first.")
def gaps_open(topic: str | None = None, course: str | None = None) -> str:
    return tools.gaps_open(topic=topic, course=course)


@server.tool(description="Gaps due for re-check today.")
def gaps_due(limit: int = 10, topic: str | None = None) -> str:
    return tools.gaps_due(limit=limit, topic=topic)


@server.tool(description="Grade a gap re-check: 0 again, 1 hard, 2 good, 3 easy. Stays open until explained.")
def gap_review(gap_id: str, grade: int, note: str = "") -> str:
    return tools.gap_review(gap_id, grade, note)


@server.tool(description="Close a gap once the student has explained it back; the text becomes the note.")
def gap_resolve(gap_id: str, resolution: str) -> str:
    return tools.gap_resolve(gap_id, resolution)


def main() -> None:
    config.ensure_dirs()
    server.run("stdio")


if __name__ == "__main__":
    main()
