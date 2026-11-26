"""Tool implementations shared by the MCP server and the CLI.

Everything returns compact markdown: citations already formatted, quotes
verbatim, no rendering instructions for the caller to invent.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import cards, config, db, gaps, normalize, progress

MAX_TEXT = 1800


def _need_index() -> None:
    if not config.DB_PATH.exists():
        raise RuntimeError("index not built yet — run `uv run learn ingest`")


def cite(source_id: str, page_label: str, section: str | None = None) -> str:
    sec = f" §{section}" if section else ""
    if not page_label or page_label == "doc":
        return f"[{source_id}{sec}]"
    return f"[{source_id} p.{page_label}{sec}]"


def _quality(source_id: str) -> dict:
    row = db.source(source_id)
    if not row:
        return {}
    try:
        return json.loads(row["quality"] or "{}")
    except Exception:
        return {}


# --------------------------------------------------------------- reference


def list_sources() -> str:
    _need_index()
    rows = db.sources()
    if not rows:
        return "No sources indexed. Drop PDFs in `sources/` and run `/ingest`."
    lines = []
    current_topic = None
    for r in rows:
        if r["topic"] != current_topic:
            current_topic = r["topic"]
            lines.append(f"\n## {current_topic}")
        q = _quality(r["id"])
        flags = []
        if r["extraction"] == "ocr":
            flags.append("OCR")
        elif r["extraction"] == "text-partial":
            flags.append("partial OCR")
        if q.get("verdict") == "warn":
            flags.append("verify formulas visually")
        if r["kind"] == "solution":
            flags.append("sealed")
        if r["kind"] == "exercise":
            flags.append("exercises")
        flag = f" ({', '.join(flags)})" if flags else ""
        course = f" · {r['course']}" if r["course"] else ""
        tags = ""
        try:
            extra = [t for t in (r["topics"] or "").split(",") if t and t != r["topic"]]
        except Exception:
            extra = []
        if extra:
            tags = " · also tagged " + ", ".join(extra)
        lines.append(
            f"- `{r['id']}` — {r['title']} · {r['pages']} pp{course}{flag}{tags}"
        )
    st = db.stats()
    lines.append(f"\n{st['pages']} pages, {st['passages']} passages, {st['exercises']} exercises.")
    return "\n".join(lines)


def search(query: str, scope: str = "all", value: str | None = None, limit: int = 8) -> str:
    _need_index()
    scope = scope if scope in ("all", "topic", "course", "source") else "all"
    hits = db.search(query, scope=scope if scope != "all" else None, value=value, limit=limit)
    if not hits:
        return f"No passages match `{query}`. Try different wording, or check `list_sources`."
    out = []
    for i, h in enumerate(hits, start=1):
        q = _quality(h.source_id)
        ocr = " · transcribed (OCR)" if q.get("verdict") == "ocr" else ""
        out.append(
            f"[{i}] {cite(h.source_id, h.page_label, h.section)} {h.title}{ocr}\n{h.text}"
        )
    return "\n\n".join(out)


def find_statement(quote: str, scope: str = "all", value: str | None = None, limit: int = 5) -> str:
    """Locate a near-verbatim statement; exact substring first, then fuzzy."""
    _need_index()
    from rapidfuzz import fuzz, process

    rows = db.all_passages(scope=scope if scope != "all" else None, value=value)
    if not rows:
        return "No indexed text in that scope."
    displays = [r["display"] for r in rows]
    needle = " ".join(quote.split())
    flat_needle = normalize.flat(needle)
    exact = [i for i, d in enumerate(displays) if flat_needle and flat_needle in normalize.flat(d)][:limit]
    picked = []
    for i in exact:
        picked.append((100.0, rows[i]))
    if len(picked) < limit:
        scored = process.extract(
            needle, displays, scorer=fuzz.partial_ratio, limit=limit * 3, score_cutoff=70
        )
        seen = set(exact)
        for _text, score, idx in scored:
            if idx in seen:
                continue
            picked.append((float(score), rows[idx]))
            if len(picked) >= limit * 2:
                break
    if not picked:
        return (
            f"Not found in the indexed sources: `{quote[:160]}`.\n"
            "This may be your paraphrase, or from a source that is not ingested."
        )
    lines = []
    for score, row in picked[:limit]:
        verdict = "exact" if score >= 99.9 else f"{score:.0f}% match"
        section = row["section"]
        lines.append(
            f"{cite(row['source_id'], row['page_label'], section)} ({verdict})\n{row['display'][:MAX_TEXT]}"
        )
    return "\n\n".join(lines)


def verify_quote(quote: str, source_id: str | None = None) -> str:
    _need_index()
    from rapidfuzz import fuzz

    scope, value = ("source", source_id) if source_id else (None, None)
    rows = db.all_passages(scope=scope, value=value)
    if not rows:
        return "No indexed text to verify against."
    needle = " ".join(quote.split()).lower()
    flat_needle = normalize.flat(quote)
    best_row, best = None, 0.0
    for row in rows:
        hay = row["display"].lower()
        if flat_needle and flat_needle in normalize.flat(row["display"]):
            best_row, best = row, 100.0
            break
        score = fuzz.partial_ratio(needle, hay)
        if score > best:
            best_row, best = row, float(score)
    if not best_row:
        return "No match."
    if best >= 99.9:
        verdict = "VERBATIM — safe to quote."
    elif best >= 85:
        verdict = f"NEAR-VERBATIM ({best:.0f}%) — do not present as an exact quote."
    else:
        verdict = f"NOT FOUND ({best:.0f}% best match) — treat as your own words, not a source quote."
    loc = cite(best_row["source_id"], best_row["page_label"], best_row["section"])
    return f"{verdict}\n{loc}\n{best_row['display'][:MAX_TEXT]}"


def read_page(source_id: str, page: str | int) -> str:
    _need_index()
    src = db.source(source_id)
    if not src:
        return f"Unknown source `{source_id}`. See list_sources."
    pno = db.resolve_page(source_id, page)
    if pno is None:
        return f"Could not resolve page `{page}` for {source_id}."
    rows = db.page(source_id, pno)
    if not rows:
        return f"No text indexed for {source_id} page {page}."
    label = rows[0]["page_label"] or str(pno)
    section = rows[0]["section"]
    body = "\n\n".join(r["display"] for r in rows if r["kind"] != "heading")
    return f"{cite(source_id, label, section)} {src['title']} (pdf page {pno})\n\n{body}"


def render_page(source_id: str, page: str | int, dpi: int = 170) -> Path:
    """Render a page to PNG so formulas/diagrams can be read visually."""
    _need_index()
    from . import ocr

    src = db.source(source_id)
    if not src:
        raise RuntimeError(f"unknown source `{source_id}`")
    pno = db.resolve_page(source_id, page)
    if pno is None:
        raise RuntimeError(f"cannot resolve page `{page}`")
    pdf = config.SOURCES / src["path"]
    if pdf.suffix.lower() != ".pdf":
        raise RuntimeError(f"{source_id} is a text source ({pdf.suffix}); nothing to render")
    out = config.PAGES_DIR / source_id / f"p{pno:04d}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    if not out.exists():
        png = ocr.render_png(pdf, pno, dpi=dpi)
        out.write_bytes(png)
    return out


# --------------------------------------------------------------- exercises


def _ex_state(row) -> dict:
    return progress.get(row["topic"], row["course"], row["id"])


def list_exercises(course: str | None = None, topic: str | None = None,
                   sheet: int | None = None, query: str | None = None) -> str:
    _need_index()
    rows = db.exercises(course=course, topic=topic, sheet=sheet, query=query, limit=80)
    if not rows:
        where = " ".join(x for x in [topic, course, f"sheet {sheet}" if sheet else ""] if x)
        return f"No exercises found{' for ' + where if where else ''}."
    groups: dict[tuple, list] = {}
    for r in rows:
        key = (r["topic"], r["course"], r["sheet"], r["origin"])
        groups.setdefault(key, []).append(r)
    lines = []
    for (topic_name, course_name, sheet_no, origin), items in groups.items():
        header = f"## {topic_name}"
        if course_name:
            header += f" / {course_name}"
        if sheet_no is not None:
            header += f" / sheet {sheet_no:02d}"
        if origin == "book":
            header += " / from book"
        counts: dict[str, int] = {}
        for r in items:
            state = _ex_state(r).get("state", "unseen")
            counts[state] = counts.get(state, 0) + 1
        header += "  — " + ", ".join(f"{n} {s}" for s, n in sorted(counts.items()))
        lines.append(header)
        for r in items:
            state = _ex_state(r).get("state", "unseen")
            mark = {"unseen": "·", "attempted": "◐", "solved": "✓", "spoiled": "✗"}.get(state, "·")
            stmt = " ".join(r["display"].split())[:150]
            lines.append(f"- {mark} `{r['id']}` {stmt}")
    lines.append("\n`get_exercise <id>` for the full statement; solutions are never shown until `unlock_solution` is approved.")
    return "\n".join(lines)


def get_exercise(exercise_id: str) -> str:
    _need_index()
    row = db.exercise(exercise_id)
    if not row:
        return f"Unknown exercise `{exercise_id}`. Try list_exercises."
    state = _ex_state(row)
    entry = progress.get(row["topic"], row["course"], exercise_id)
    history = entry.get("attempts", [])
    lines = [f"{cite(row['source_id'], row['page_label'] or str(row['page']), row['section'])}", row["display"]]
    if row["section"]:
        lines.append(f"section: {row['section']}")
    lines.append(f"state: {state.get('state', 'unseen')}")
    if history:
        lines.append("attempts: " + ", ".join(f"{a['ts'][:10]} {a.get('verdict','')}" for a in history[-4:]))
    if entry.get("unlocks"):
        lines.append("solutions revealed: " + ", ".join(u["ts"][:10] + " " + u["level"] for u in entry["unlocks"]))
    return "\n\n".join(lines)


def log_attempt(exercise_id: str, verdict: str, notes: str = "") -> str:
    _need_index()
    row = db.exercise(exercise_id)
    if not row:
        return f"Unknown exercise `{exercise_id}`."
    if verdict not in ("pass", "gap", "fail"):
        return "verdict must be one of: pass, gap, fail"
    progress.record_attempt(row["topic"], row["course"], exercise_id, verdict, notes)
    return f"Logged {verdict} for `{exercise_id}`. State remains yours to set with set_exercise_state."


def set_exercise_state(exercise_id: str, state: str) -> str:
    _need_index()
    row = db.exercise(exercise_id)
    if not row:
        return f"Unknown exercise `{exercise_id}`."
    if state not in ("unseen", "attempted", "solved", "spoiled"):
        return "state must be one of: unseen, attempted, solved, spoiled"
    progress.record(row["topic"], row["course"], exercise_id, state=state)
    return f"`{exercise_id}` marked {state}."


def unlock_solution(exercise_id: str, level: str = "full", session: str | None = None) -> str:
    """Explicit, user-approved access. The caller must pass the OpenCode gate."""
    _need_index()
    row = db.exercise(exercise_id)
    if not row:
        return f"Unknown exercise `{exercise_id}`."
    if level not in ("sketch", "full"):
        return "level must be 'sketch' or 'full'"
    sealed = db.sealed_solution(exercise_id, level)
    progress.record_unlock(row["topic"], row["course"], exercise_id, level, session)
    if sealed:
        return f"UNLOCKED ({level}) — sealed solution text follows.\n\n{sealed['text']}"
    return (
        f"UNLOCKED ({level}) for `{exercise_id}` in this session.\n"
        "No stored solution exists for this exercise, so you (the tutor) may now work it out "
        "in full. Before this unlock you were required to stay on hints.\n"
        f"Statement for reference:\n{row['display']}"
    )


# ------------------------------------------------------------------- cards


def cards_due(limit: int = 10, topic: str | None = None) -> str:
    items = cards.due(limit=limit, topic=topic)
    if not items:
        s = cards.summary()
        return f"Nothing due. {s['total']} cards total."
    out = []
    for c in items:
        ref = f" ({c['ref']})" if c.get("ref") else ""
        out.append(f"- `{c['id']}` {c['question']}{ref}")
    return "\n".join(out)


def card_add(question: str, answer: str, ref: str = "", topic: str = "") -> str:
    c = cards.add(question, answer, ref, topic)
    return f"Card `{c['id']}` stored (due {c['due']})."


def card_review(card_id: str, grade: int) -> str:
    c = cards.review(card_id, int(grade))
    if not c:
        return f"Unknown card `{card_id}`."
    return f"`{c['id']}` → interval {c['interval']}d, ease {c['ease']}, due {c['due']}."


# -------------------------------------------------------------------- gaps


def gap_add(title: str, question: str = "", source_id: str = "", page: str = "",
            section: str = "", quote: str = "", topic: str = "", course: str = "") -> str:
    """Record something not yet understood, pinned to its source location."""
    if not title.strip():
        return "A gap needs at least a title."
    if source_id and not db.source(source_id) and config.DB_PATH.exists():
        return f"Unknown source `{source_id}`. Omit it or use list_sources."
    gap = gaps.add(title, question=question, source_id=source_id, page=page,
                   section=section, quote=quote, topic=topic, course=course)
    ref = cite(source_id, page, section) if source_id else "no citation"
    return (
        f"Gap `{gap['id']}` recorded — {ref}, review on {gap['due']}.\n{title.strip()}"
        + (f"\nNarrowing question: {question.strip()}" if question.strip() else "")
    )


def gaps_open(topic: str | None = None, course: str | None = None) -> str:
    items = gaps.open_gaps(topic=topic, course=course)
    if not items:
        s = gaps.summary()
        return f"No open gaps. {s['resolved']} resolved so far."
    out = []
    for g in items:
        ref = cite(g["source_id"], g["page"], g.get("section")) if g.get("source_id") else ""
        q = f" — {g['question']}" if g.get("question") else ""
        out.append(f"- `{g['id']}` {g['title']}{q} {ref}".rstrip())
    s = gaps.summary()
    return "\n".join(out) + f"\n\n{s['open']} open, {s['due']} due today."


def gaps_due(limit: int = 10, topic: str | None = None) -> str:
    items = gaps.due(limit=limit, topic=topic)
    if not items:
        s = gaps.summary()
        return f"No gaps due. {s['open']} open, {s['resolved']} resolved."
    out = []
    for g in items:
        ref = cite(g["source_id"], g["page"], g.get("section")) if g.get("source_id") else ""
        out.append(f"- `{g['id']}` {g['title']} {ref}".rstrip())
    return "\n".join(out)


def gap_review(gap_id: str, grade: int, note: str = "") -> str:
    gap = gaps.review(gap_id, int(grade), note)
    if not gap:
        return f"Unknown gap `{gap_id}`."
    return (
        f"`{gap_id}` reviewed (grade {grade}) → interval {gap['interval']}d, "
        f"ease {gap['ease']}, due {gap['due']}. Still open until you explain it back."
    )


def gap_resolve(gap_id: str, resolution: str) -> str:
    if not resolution.strip():
        return "Record how it resolved — that text becomes the note."
    gap = gaps.resolve(gap_id, resolution)
    if not gap:
        return f"Unknown gap `{gap_id}`."
    return (
        f"Gap `{gap_id}` resolved.\n{resolution.strip()}\n\n"
        "Append this to the course notes and offer one recall card."
    )
