"""Path classification: topic, course, kind, sheet number.

Layout is a hint, never a requirement: a mislaid file still classifies from
its filename, and ``learn layout`` suggests where it belongs.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

LECTURE_PAT = re.compile(r"(lect(ure)?[\s_-]*\d|slides?|vorlesung|vorl[\s_-]*\d)", re.I)
EXERCISE_PAT = re.compile(
    r"(sheet|blatt|uebung|übung|exercise|exercises|pset|problem[\s_-]*set|assignment|"
    r"tutorial|homework|hausaufgabe|week[\s_-]*\d)",
    re.I,
)
SOLUTION_PAT = re.compile(r"(solution|loesung|lösung|musterloesung|musterlösung|answer|answers)", re.I)
BOOK_PAT = re.compile(r"(book|textbook|script|skript|notes)", re.I)

STOPWORDS = {"of", "the", "and", "in", "for", "to", "a", "an", "on", "with", "de", "der", "die", "das"}

SHEET_PAT = re.compile(r"(?:sheet|blatt|uebung|übung|exercise[s]?|pset|assignment|week|tutorial)[\s_-]*0*(\d{1,3})", re.I)


def slugify(text: str, maxlen: int = 60) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text[:maxlen].strip("-") or "source"


GENERIC = {"introduction", "principles", "fundamentals", "basics", "foundations",
           "advanced", "selected", "topics", "course", "lecture", "seminar", "proseminar"}


def course_code(dirname: str) -> str:
    """'MA-INF 1323 - Computational Topology' -> 'ct'.

    Module codes and generic nouns are dropped so the code names the subject.
    """
    title = re.sub(r"^[A-Za-z]{1,6}(?:[- ][A-Za-z]+)?[\s-]*\d{2,5}\s*[-–—:]?\s*", "", dirname).strip()
    if not title:
        title = dirname
    words = [w for w in re.split(r"[^A-Za-z0-9]+", title) if w and not w.isdigit()]
    keep = [w for w in words if w.lower() not in STOPWORDS and w.lower() not in GENERIC]
    if not keep:
        keep = words
    initials = "".join(w[0].lower() for w in keep)
    if len(initials) < 2:
        m = re.search(r"(\d{3,4})", dirname)
        initials = f"c{m.group(1)}" if m else "course"
    return initials[:4]


LECTURE_NUM = re.compile(r"^(?:lecture|lect|vorlesung|vorl)[\s_-]*0*(\d{1,2}(?:\.\d{1,2})?[a-z]?)", re.I)
LEADING_NUM = re.compile(r"^0*(\d{1,2}(?:\.\d{1,2})?[a-z]?)\b")
EXERCISE_NUM = re.compile(r"(?:exercise|sheet|blatt|uebung|pset)[\s_-]*0*(\d{1,2})(?![0-9])", re.I)


def _lecture_token(text: str) -> str | None:
    m = LECTURE_NUM.match(text) or LEADING_NUM.match(text)
    if not m:
        return None
    token = m.group(1)
    m2 = re.match(r"0*(\d+)", token)
    if not m2:
        return None
    return f"{int(m2.group(1)):02d}" + token[len(m2.group(0)):]


def id_hint(filename: str) -> str:
    """Descriptive tail of a lecture filename, for disambiguating ids."""
    stem = Path(filename).stem
    rest = LECTURE_NUM.sub("", stem, count=1)
    if rest == stem:
        rest = LEADING_NUM.sub("", stem, count=1)
    return slugify(rest, 24).strip("-")


def sheet_number(filename: str) -> int | None:
    m = SHEET_PAT.search(filename)
    if m:
        return int(m.group(1))
    m = re.search(r"0*(\d{1,3})", Path(filename).stem)
    return int(m.group(1)) if m else None


def detect_kind(filename: str, parent_dirs: list[str]) -> str:
    name = Path(filename).stem
    dirs = " ".join(parent_dirs).lower()
    if SOLUTION_PAT.search(name):
        return "solution"
    if EXERCISE_PAT.search(name) or "exercise" in dirs:
        return "exercise"
    if LECTURE_PAT.search(name) or "lecture" in dirs:
        return "lecture"
    if BOOK_PAT.search(name):
        return "book"
    return "reference"


@dataclass
class Classification:
    topic: str
    course: str | None      # slug of course dir, None for topic-level files
    course_dirname: str | None
    course_code: str        # short prefix for ids
    kind: str
    sheet: int | None
    canonical: str          # canonical relative path

    def source_id(self, filename: str) -> str:
        stem = Path(filename).stem
        code = self.course_code
        if code and self.course:
            if self.kind in ("exercise", "solution") and self.sheet is not None:
                prefix = "ex" if self.kind == "exercise" else "sol"
                return f"{code}-{prefix}{self.sheet:02d}"
            token = _lecture_token(stem)
            if token and self.kind in ("lecture", "book", "reference"):
                return f"{code}-lect{token}"
            slug = slugify(stem, 40)
            return slug if slug.startswith(f"{code}-") else f"{code}-{slug}"
        return slugify(stem, 48)


def classify(rel_path: Path) -> Classification:
    parts = list(rel_path.parts)
    filename = parts[-1]
    dirs = parts[:-1]

    topic = dirs[0] if dirs else "unsorted"
    course = None
    code = ""
    kind = detect_kind(filename, dirs)

    # A course dir is any directory below the topic that contains lecture/
    # exercise material, or whose name looks like a course listing.
    for d in dirs[1:]:
        if re.search(r"(ma-?inf|modul|course|lecture|übung|uebung)", d, re.I) and d.lower() not in (
            "lectures",
            "lecture slides",
            "slides",
            "exercises",
            "books",
        ):
            course = slugify(d)
            code = course_code(d)
            break

    if "/exercises/" in f"/{rel_path.as_posix()}/" or kind == "exercise":
        kind = "solution" if kind == "solution" else "exercise"

    if course and kind in ("lecture", "exercise", "solution"):
        bucket = {"lecture": "lectures", "exercise": "exercises", "solution": "exercises"}[kind]
        canonical = f"{topic}/{course}/{bucket}/{filename}"
    elif course:
        canonical = f"{topic}/{course}/{filename}"
    else:
        canonical = f"{topic}/{'books' if kind in ('book', 'reference') else 'other'}/{filename}"

    return Classification(
        topic=topic,
        course=course,
        course_dirname=next((d for d in dirs[1:] if slugify(d) == course), None),
        course_code=code,
        kind=kind,
        sheet=sheet_number(filename) if kind in ("exercise", "solution") else None,
        canonical=canonical,
    )
