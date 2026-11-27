"""Pull new lecture/exercise PDFs from the Syncthing study tree into sources/.

The Sync tree is the source of truth for course material; this imports copies for
the courses that already exist in the repository, and never touches anything else.
"""

from __future__ import annotations

import difflib
import hashlib
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from . import classify as classify_mod
from . import config

SUPPORTED = {".pdf", ".typ", ".tex", ".md"}
LECTURE_DIRS = {"vorlesung", "vorlesungen", "lecture", "lectures", "lecture slides", "lecture_slides", "slides", "vl", "vorl"}
EXERCISE_DIRS = {"uebung", "uebungen", "übung", "exercise", "exercises", "sheet", "sheets", "blatt", "blaetter", "blätter", "pset", "assignment", "tutorial", "aufgaben"}
SUBMISSION_DIRS = {"abgaben", "abgabe", "submission", "submissions", "hausaufgaben", "handins"}
SEMESTER = re.compile(r"^(WS|SS)\d{4}$", re.I)
MODULE = re.compile(r"ma[\s-]*inf[\s-]*(\d{3,4})", re.I)
STOPWORDS = {"introduction", "intro", "to", "the", "of", "and", "in", "for", "a", "an", "on", "with", "course"}


@dataclass
class Course:
    slug: str
    topic: str
    tokens: set[str]
    module: str | None = None


@dataclass
class Item:
    src: Path
    rel: str
    action: str                     # new | imported | revised | no_course | ambiguous | unscoped | skipped_dir | skipped_type | no_kind
    course: Course | None = None
    kind: str | None = None
    slot: str | None = None
    dest: Path | None = None
    note: str = ""
    options: list = field(default_factory=list)


@dataclass
class Plan:
    items: list[Item] = field(default_factory=list)

    def by_action(self, action: str) -> list[Item]:
        return [i for i in self.items if i.action == action]


def _tokens(text: str) -> set[str]:
    words = [w for w in re.split(r"[^a-z0-9]+", text.lower()) if w]
    return {w for w in words if len(w) > 1 and w not in STOPWORDS and not w.isdigit()}


def courses_from_rows(rows) -> list[Course]:
    out = []
    for row in rows:
        slug = row["course"]
        if not slug:
            continue
        m = re.search(r"\b(\d{3,4})\b", slug)
        out.append(Course(slug=slug, topic=row["topic"], tokens=_tokens(slug),
                          module=m.group(1) if m else None))
    unique = {}
    for c in out:
        unique[(c.topic, c.slug)] = c
    return list(unique.values())


def newest_semester(root: Path) -> str | None:
    best = None
    for child in root.iterdir() if root.exists() else []:
        if child.is_dir() and SEMESTER.match(child.name):
            m = SEMESTER.match(child.name)
            key = (int(child.name[2:]), 1 if m.group(1).upper() == "WS" else 0)
            if best is None or key > best[0]:
                best = (key, child.name)
    return best[1] if best else None


def hash_index(root: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for f in root.rglob("*"):
        if f.is_file():
            out[hashlib.sha256(f.read_bytes()).hexdigest()] = f.relative_to(root).as_posix()
    return out


def course_folder(rel: Path) -> str | None:
    parts = rel.parts
    return parts[0] if len(parts) > 1 else None


def kind_from_path(rel: Path) -> tuple[str | None, str | None]:
    """(kind, skip_reason) from directory names, then the filename."""
    dirs = [p.lower() for p in rel.parts[:-1]]
    if any(d in SUBMISSION_DIRS for d in dirs):
        return None, "submission"
    if any(d in EXERCISE_DIRS for d in dirs):
        return "exercise", None
    if any(d in LECTURE_DIRS for d in dirs):
        return "lecture", None
    guess = classify_mod.detect_kind(rel.name, dirs)
    if guess in ("lecture", "exercise"):
        return guess, None
    return None, None


def slot_of(kind: str, filename: str) -> str | None:
    if kind == "lecture":
        return classify_mod._lecture_token(Path(filename).stem)
    if kind == "exercise":
        n = classify_mod.sheet_number(filename)
        return str(n) if n is not None else None
    return None


def match_course(folder: str, courses: list[Course],
                 remembered: dict[str, str]) -> tuple[Course | None, str, list[Course]]:
    low = folder.strip().lower()
    for c in courses:
        if remembered.get(c.slug, "").strip().lower() == low:
            return c, "remembered", []
    m = MODULE.search(folder)
    if m:
        hits = [c for c in courses if c.module == m.group(1)]
        if len(hits) == 1:
            return hits[0], "module code", []
        if len(hits) > 1:
            return None, "ambiguous", hits
    toks = _tokens(folder)
    hits = [c for c in courses if toks and toks <= c.tokens]
    if len(hits) == 1:
        return hits[0], "title", []
    if len(hits) > 1:
        return None, "ambiguous", hits
    # close but not exact: report as ambiguous rather than guessing
    near = [c for c in courses
            if difflib.SequenceMatcher(None, " ".join(sorted(toks)), " ".join(sorted(c.tokens))).ratio() >= 0.7]
    if near:
        return None, "ambiguous", near
    return None, "none", []


def build_plan(sync_root: Path, semester: str, sources_root: Path, courses: list[Course],
               remembered: dict[str, str], skip_dirs: list[str] | None = None) -> Plan:
    skip = {d.lower() for d in (skip_dirs or [])}
    base = sync_root / semester
    plan = Plan()
    if not base.exists():
        return plan
    existing = hash_index(sources_root) if sources_root.exists() else {}

    for f in sorted(base.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(base)
        relstr = rel.as_posix()
        if rel.name.startswith("."):
            continue
        if f.suffix.lower() not in SUPPORTED:
            plan.items.append(Item(f, relstr, "skipped_type", note=f.suffix or "no extension"))
            continue
        folder = course_folder(rel)
        if folder is None:
            plan.items.append(Item(f, relstr, "unscoped", note="not inside a course folder"))
            continue
        if folder.lower() in skip or any(p.lower() in skip for p in rel.parts[:-1]):
            plan.items.append(Item(f, relstr, "skipped_dir", note="skipped directory"))
            continue

        kind, why = kind_from_path(rel)
        if why == "submission":
            plan.items.append(Item(f, relstr, "skipped_dir", note="hand-ins / submissions"))
            continue
        course, method, options = match_course(folder, courses, remembered)
        if course is None:
            action = "ambiguous" if options else "no_course"
            plan.items.append(Item(f, relstr, action, note=method, options=options))
            continue
        if kind is None:
            plan.items.append(Item(f, relstr, "no_kind", course=course, note="no lecture/exercise folder"))
            continue

        digest = hashlib.sha256(f.read_bytes()).hexdigest()
        bucket = "lectures" if kind == "lecture" else "exercises"
        dest = sources_root / course.topic / course.slug / bucket / f.name
        slot = slot_of(kind, f.name)
        note = f"{method}" + ("" if slot else "; no number detected")

        if digest in existing:
            plan.items.append(Item(f, relstr, "imported", course, kind, slot,
                                   dest, f"same as {existing[digest]}"))
        elif dest.exists():
            plan.items.append(Item(f, relstr, "revised", course, kind, slot, dest, note))
        else:
            plan.items.append(Item(f, relstr, "new", course, kind, slot, dest, note))
    return plan


def mirror_to_config(slug: str, sync_dir: str, path: Path | None = None) -> bool:
    """Remember a folder→course mapping in sources.toml. Returns True if written."""
    path = path or config.CONFIG_PATH
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    header = f'[courses."{slug}"]'
    line = f'sync_dir = "{sync_dir}"'
    if header in text:
        if "sync_dir" in text.split(header, 1)[1].split("[", 1)[0]:
            return False
        text = text.replace(header, header + "\n" + line, 1)
    else:
        text = text.rstrip() + f"\n\n{header}\n{line}\n"
    path.write_text(text, encoding="utf-8")
    return True


def apply(plan: Plan, interactive: bool = False) -> tuple[int, int]:
    """Copy the plan's new items. Returns (copied, skipped)."""
    copied = skipped = 0
    for item in plan.by_action("new"):
        item.dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item.src, item.dest)
        copied += 1
    if interactive:
        for item in plan.by_action("revised"):
            print(f"\nrevised: {item.rel}\n   -> {item.dest}")
            answer = input("   [r]eplace, [k]eep both, [s]kip? ").strip().lower()
            if answer.startswith("r"):
                shutil.copy2(item.src, item.dest)
                copied += 1
            elif answer.startswith("k"):
                alt = item.dest.with_name(f"{item.dest.stem}-v2{item.dest.suffix}")
                shutil.copy2(item.src, alt)
                copied += 1
            else:
                skipped += 1
    return copied, skipped
