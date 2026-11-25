"""PDF -> page-anchored paragraphs, sections, printed page labels, exercises."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

SLIDE_FOOTER = re.compile(r"^\s*\d+\s*/\s*\d+\s*$")
NUMERIC_LINE = re.compile(r"^[\s\d.,%()/–—:-]+$")
HEADING_HINT = re.compile(
    r"^\s*((chapter|section|part|appendix|lecture|kapitel|abschnitt)\b.{0,80}|\d+(\.\d+)*\s+\S.{0,80}|"
    r"(definition|theorem|lemma|corollary|proposition|example|remark|proof|exercise|problem|"
    r"definition|satz|lemma|korollar|beispiel|beweis|aufgabe)\b.{0,80})\s*$",
    re.I,
)
EXERCISE_SECTION = re.compile(r"\b(exercises?|problems?|aufgaben|übungen|uebungen)\b", re.I)
STANDALONE_EXERCISE = re.compile(
    r"^\s*(?:\d+(?:\.\d+)*\.?\s*)?(exercises?|problems?|aufgaben|übungen|uebungen)\s*[:.]?\s*$", re.I
)
NUMBERED = re.compile(
    r"(?m)^\s*(?:(\d{1,2}(?:\.\d{1,2})?)\s*[.)]|(?:exercise|problem|aufgabe|task)\s*(\d{1,2}(?:\.\d{1,2})?)\b)",
    re.I,
)
MAX_PARA = 1400


@dataclass
class Page:
    number: int          # 1-based pdf page
    label: str           # printed page / slide label, e.g. "107" or "12/84"
    section: str | None
    text: str


@dataclass
class Para:
    page: int
    page_label: str
    section: str | None
    idx: int
    text: str
    kind: str = "body"   # body | heading | exercise


@dataclass
class ExerciseItem:
    number: str
    text: str
    page: int
    page_label: str
    sheet: int | None = None


@dataclass
class Extracted:
    pages: list[Page] = field(default_factory=list)
    sections: list[tuple[int, str]] = field(default_factory=list)


def pdf_text(path: str | Path) -> str:
    proc = subprocess.run(
        ["pdftotext", "-layout", "-enc", "UTF-8", str(path), "-"],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"pdftotext failed on {path}: {proc.stderr.strip()[:200]}")
    return proc.stdout


def split_pages(text: str) -> list[str]:
    pages = text.split("\f")
    if pages and not pages[-1].strip():
        pages.pop()
    return pages


# ---------------------------------------------------------------- sections


def outline(path: str | Path) -> list[tuple[int, str]]:
    """Bookmarks as (pdf_page, 'Chapter › 4.2 Title'). Empty when absent."""
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        items = reader.outline
    except Exception:
        return []

    out: list[tuple[int, str]] = []

    def page_of(dest) -> int | None:
        try:
            return reader.get_destination_page_number(dest) + 1
        except Exception:
            return None

    def walk(nodes, parents: list[str]) -> None:
        i = 0
        while i < len(nodes):
            node = nodes[i]
            if isinstance(node, list):
                walk(node, parents)
            else:
                title = re.sub(r"[\x00-\x1f\x7f]+", " ", str(getattr(node, "title", "")))
                title = re.sub(r"\s+", " ", title).strip()
                pn = page_of(node)
                if title and pn:
                    path_parts = parents + [title]
                    out.append((pn, " › ".join(path_parts)[:160]))
                    if i + 1 < len(nodes) and isinstance(nodes[i + 1], list):
                        walk(nodes[i + 1], path_parts)
                        i += 1
            i += 1

    walk(items or [], [])
    out.sort(key=lambda t: t[0])
    return out


def section_by_page(sections: list[tuple[int, str]], page: int) -> str | None:
    current = None
    for p, title in sections:
        if p <= page:
            current = title
        else:
            break
    return current


HEADER_SECTION = re.compile(r"^(?P<title>.*?)\s{2,}Section\s+(?P<num>\d+(?:\.\d+)*)\s+\d+\s*$")
NUMBERED_HEADING = re.compile(r"^(?P<num>\d+(?:\.\d+){1,3})\.?\s+(?P<title>[A-Z][^.]{2,60})$")


def header_sections(pages: list[str]) -> list[tuple[int, str]]:
    """Sections from running headers ('Van Kampen's Theorem  Section 1.2  51')
    or numbered headings ('5.2. Transport'), for documents without bookmarks."""
    found: list[tuple[int, str]] = []
    for i, text in enumerate(pages, start=1):
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        title = None
        for ln in lines[:3]:
            m = HEADER_SECTION.match(ln)
            if m and m.group("title"):
                title = f"{m.group('num')} {m.group('title').strip()}"
                break
            m = NUMBERED_HEADING.match(ln)
            if m:
                title = f"{m.group('num')} {m.group('title').strip()}"
                break
        if title:
            found.append((i, title))
    return found


# -------------------------------------------------------------- page labels


def page_labels(pages: list[str], offset: int = 0) -> dict[int, str]:
    """Map pdf page -> printed label, validated by a consistent offset.

    Numbers are read from header/footer lines (leading, trailing, or alone),
    the modal offset is taken as truth, and every page between the first and
    last detected number inherits it. Slide decks ("12/84") are kept verbatim.
    """
    from collections import Counter

    numeric: dict[int, int] = {}
    slide: dict[int, str] = {}
    for i, text in enumerate(pages, start=1):
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        for ln in lines[:2] + lines[-2:]:
            m = re.fullmatch(r"(\d{1,3})\s*/\s*(\d{1,3})", ln)
            if m:
                slide[i] = f"{m.group(1)}/{m.group(2)}"
                break
            num = None
            if re.fullmatch(r"\d{1,4}", ln):
                num = int(ln)
            else:
                m = re.match(r"^(\d{1,4})\s{2,}\S", ln)
                if m:
                    num = int(m.group(1))
                else:
                    m = re.search(r"^(?:.*?\S)\s{2,}(\d{1,4})$", ln)
                    if m:
                        num = int(m.group(1))
            if num is not None:
                numeric[i] = num
                break

    labels: dict[int, str] = dict(slide)
    if len(numeric) >= 3:
        offsets = Counter(num - page for page, num in numeric.items())
        best = offsets.most_common(1)[0][0]
        first, last = min(numeric), max(numeric)
        for page in range(first, last + 1):
            printed = page + best
            if printed >= 1:
                labels[page] = str(printed + offset)
    else:
        for page, num in numeric.items():
            labels[page] = str(num + offset)
    return labels


# ---------------------------------------------------------------- chunking


def _join_lines(block: str) -> str:
    out = ""
    for line in block.splitlines():
        line = line.rstrip()
        if not line.strip():
            continue
        if not out:
            out = line.strip()
        elif out.endswith("-") and not out.endswith("--"):
            out += line.lstrip()
        else:
            out += " " + line.strip()
    return re.sub(r"[ \t]{2,}", " ", out).strip()


def _split_long(text: str, limit: int = MAX_PARA) -> list[str]:
    if len(text) <= limit:
        return [text]
    parts, buf = [], ""
    for sentence in re.split(r"(?<=[.!?;:])\s+", text):
        if len(buf) + len(sentence) + 1 > limit and buf:
            parts.append(buf.strip())
            buf = sentence
        else:
            buf = (buf + " " + sentence).strip()
    if buf:
        parts.append(buf.strip())
    return parts


def paragraphs(page_text: str, mode: str = "book") -> list[tuple[str, str]]:
    """Return [(kind, text)] paragraphs merged across pdftotext line wraps."""
    lines = page_text.splitlines()
    if mode == "slide":
        kept = []
        for ln in lines:
            if SLIDE_FOOTER.match(ln):
                continue
            if NUMERIC_LINE.fullmatch(ln) and len(ln.strip()) > 0:
                continue
            kept.append(ln)
        lines = kept
    blocks: list[str] = []
    cur: list[str] = []
    for ln in lines:
        if ln.strip():
            cur.append(ln)
        elif cur:
            blocks.append("\n".join(cur))
            cur = []
    if cur:
        blocks.append("\n".join(cur))

    merged: list[tuple[str, str]] = []
    for block in blocks:
        text = _join_lines(block)
        if not text:
            continue
        heading = bool(HEADING_HINT.match(text)) and len(text) < 120
        kind = "heading" if heading else "body"
        if merged and not heading and len(text) < 45 and merged[-1][0] == "body":
            merged[-1] = ("body", (merged[-1][1] + " " + text).strip())
            continue
        for piece in _split_long(text):
            merged.append((kind, piece))
    return merged


# --------------------------------------------------------------- exercises


def split_numbered(text: str) -> list[tuple[str, str]]:
    """Split exercise text into (number, body) items."""
    marks = list(NUMBERED.finditer(text))
    if not marks:
        return []
    out: list[tuple[str, str]] = []
    for i, m in enumerate(marks):
        number = m.group(1) or m.group(2) or str(i + 1)
        start = m.end()
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        body = re.sub(r"\s+", " ", text[start:end]).strip()
        if len(body) > 20:
            out.append((number, body))
    return out


EXERCISE_HEAD = re.compile(
    r"\b(?:exercise|problem|aufgabe|task)\s+(\d{1,2}(?:\.\d{1,2})?)\s*[:.)]", re.I
)


def split_exercises(text: str) -> list[tuple[str, str]]:
    """Top-level exercises on a sheet ('Exercise 3.1: …'), ignoring sub-tasks."""
    marks = list(EXERCISE_HEAD.finditer(text))
    if marks:
        out: list[tuple[str, str]] = []
        for i, m in enumerate(marks):
            start = m.end()
            end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
            body = re.sub(r"\s+", " ", text[start:end]).strip().lstrip(":.-")
            if len(body) > 20:
                out.append((m.group(1), body))
        return out
    return split_numbered(text)


def exercise_slice(text: str) -> str | None:
    """Text from a standalone 'Exercises' heading to the end of the page."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        candidate = line.strip().lstrip("#").strip()
        if STANDALONE_EXERCISE.match(candidate):
            return "\n".join(lines[i:])
    return None
