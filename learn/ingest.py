"""Ingest pipeline: discover -> assess -> extract (or OCR) -> index."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import classify as classify_mod
from . import config, db, extract, normalize, ocr, quality as quality_mod


@dataclass
class IngestReport:
    new: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    sealed: list[str] = field(default_factory=list)
    ocr: list[str] = field(default_factory=list)
    duplicates: list[str] = field(default_factory=list)
    passages: int = 0
    exercises: int = 0
    seconds: float = 0.0

    def summary(self) -> str:
        lines = [f"+ {r}" for r in self.new]
        lines += [f"~ {r}" for r in self.changed]
        lines += [f"- {r}" for r in self.removed]
        lines += [f"= {r} (sealed; solutions never enter the search index)" for r in self.sealed]
        lines += [f"* {r} (OCR)" for r in self.ocr]
        lines += [f"! {r} (duplicate content, skipped)" for r in self.duplicates]
        lines.append(
            f"= {len(self.unchanged)} unchanged, {self.passages} passages, "
            f"{self.exercises} exercises, {self.seconds:.1f}s"
        )
        return "\n".join(lines)


def discover() -> list[Path]:
    if not config.SOURCES.exists():
        return []
    files = []
    for p in sorted(config.SOURCES.rglob("*")):
        if p.is_file() and p.suffix.lower() == ".pdf":
            if any(part.startswith(".") for part in p.parts):
                continue
            files.append(p)
    return files


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def pdf_title(path: Path) -> str:
    try:
        proc = subprocess.run(["pdfinfo", str(path)], capture_output=True, text=True, timeout=30)
        for line in proc.stdout.splitlines():
            if line.startswith("Title:"):
                title = line.split(":", 1)[1].strip()
                looks_like_file = re.search(r"\.(dvi|tex|pdf|docx?|indd|qxd)$", title, re.I)
                if title and not looks_like_file and title.lower() != "untitled":
                    return title
    except Exception:
        pass
    stem = path.stem.replace("_", " ").replace("-", " ").strip()
    return stem[:1].upper() + stem[1:] if stem else path.stem


def _existing() -> dict[str, dict]:
    """sha256 -> {id, path} from the current index, for stable ids across rebuilds."""
    if not config.DB_PATH.exists():
        return {}
    try:
        con = db.connect()
        rows = con.execute("SELECT id, sha256, path FROM sources").fetchall()
        con.close()
        return {r["sha256"]: {"id": r["id"], "path": r["path"]} for r in rows if r["sha256"]}
    except Exception:
        return {}


def build(force_ocr: bool = False, ocr_limit: int | None = None, only: str | None = None,
          workers: int = 4, verbose: bool = True, report_progress: bool = True) -> IngestReport:
    started = time.time()
    config.ensure_dirs()
    cfg = config.load_config()
    report = IngestReport()
    old = _existing()
    used_ids = {v["id"] for v in old.values()}
    seen_hashes: dict[str, str] = {}

    files = discover()
    if only:
        files = [f for f in files if only in f.as_posix()]

    tmp = config.INDEX / "learn-build.db"
    for suffix in ("", "-wal", "-shm"):
        Path(str(tmp) + suffix).unlink(missing_ok=True)
    con = db.create(tmp)

    seen_paths: set[str] = set()
    used_eids: set[str] = set()

    for path in files:
        rel_posix = config.rel(path)
        cls = classify_mod.classify(Path(rel_posix))
        sha = sha256_file(path)
        override = cfg.override(rel_posix)

        if sha in seen_hashes:
            report.duplicates.append(f"{rel_posix} (same content as {seen_hashes[sha]})")
            seen_paths.add(rel_posix)
            continue
        seen_hashes[sha] = rel_posix

        topic = override.topic or cls.topic
        course = override.course if override.course is not None else cls.course
        kind = override.kind or cls.kind

        prev = old.get(sha)
        if prev:
            source_id = prev["id"]
            if override.alias and override.alias != source_id and override.alias not in used_ids:
                used_ids.discard(source_id)
                used_ids.add(override.alias)
                report.changed.append(f"{prev['id']} -> {override.alias} (alias)")
                source_id = override.alias
            elif prev["path"] != rel_posix:
                report.changed.append(f"{prev['path']} -> {rel_posix}")
            else:
                report.unchanged.append(rel_posix)
        else:
            base = override.alias or cls.source_id(path.name)
            source_id = base
            n = 2
            while source_id in used_ids:
                source_id = f"{base}-{n}"
                n += 1
            used_ids.add(source_id)
            report.new.append(rel_posix)
        seen_paths.add(rel_posix)

        raw = extract.pdf_text(path)
        raw_pages = extract.split_pages(raw)
        n_pages = max(1, len(raw_pages))
        qual = quality_mod.assess(str(path), raw, n_pages)

        policy = override.ocr or cfg.defaults.get("ocr", "auto")
        extraction = "text"
        if kind != "solution" and (policy == "always" or force_ocr):
            extraction = "ocr"
        elif kind != "solution" and policy == "auto" and qual.verdict == "ocr":
            extraction = "ocr"

        pages_text = raw_pages
        if extraction == "ocr":
            try:
                cached = ocr.ensure(
                    source_id, path, n_pages, workers=workers, limit=ocr_limit,
                    progress=(lambda done, total: print(f"    ocr {source_id}: {done}/{total}", flush=True))
                    if verbose else None,
                )
                if len(cached) >= n_pages:
                    pages_text = [cached.get(i, raw_pages[i - 1] if i - 1 < len(raw_pages) else "")
                                  for i in range(1, n_pages + 1)]
                    report.ocr.append(rel_posix)
                else:
                    extraction = "text-partial"
            except Exception as exc:
                print(f"    OCR failed for {rel_posix}: {exc}; using text layer", flush=True)
                extraction = "text"
                qual.reasons.append(f"ocr failed: {exc}")

        labels = extract.page_labels(raw_pages, offset=override.page_offset)
        label_map = {str(p): lab for p, lab in labels.items()}
        if override.page_label_start:
            for i in range(1, n_pages + 1):
                label_map.setdefault(str(i), str(override.page_label_start + i - 1))
        sections = extract.outline(path)
        if not sections:
            sections = extract.header_sections(pages_text)
        title = pdf_title(path)

        con.execute(
            """INSERT INTO sources(id, topic, course, course_code, kind, title, path, sha256,
                                   pages, extraction, quality, page_labels, ingested_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                source_id, topic, course, cls.course_code, kind, title, rel_posix, sha,
                n_pages, extraction,
                json.dumps({"verdict": qual.verdict, "reasons": qual.reasons,
                            "chars_per_page": qual.chars_per_page,
                            "strong_per_1k": qual.strong_per_1k, "weak_per_1k": qual.weak_per_1k,
                            "unicode_per_1k": qual.unicode_per_1k,
                            "thin_pages": qual.thin_pages}),
                json.dumps(label_map), time.time(),
            ),
        )

        if kind == "solution":
            report.sealed.append(rel_posix)
            continue

        mode = "slide" if kind == "lecture" or qual.chars_per_page < 1200 else "book"
        rows = []
        for pno, text in enumerate(pages_text, start=1):
            page_label = label_map.get(str(pno), str(pno))
            section = extract.section_by_page(sections, pno)
            for idx, (pkind, para_text) in enumerate(extract.paragraphs(text, mode=mode)):
                if len(para_text) < 3:
                    continue
                rows.append((source_id, pno, page_label, section, idx, pkind,
                             para_text, normalize.search_text(para_text)))
        con.executemany(
            "INSERT INTO passages(source_id, page, page_label, section, para, kind, display, search)"
            " VALUES (?,?,?,?,?,?,?,?)",
            rows,
        )
        report.passages += len(rows)

        ex_rows = []
        for pno, text in enumerate(pages_text, start=1):
            section = extract.section_by_page(sections, pno) if sections else None
            if kind == "exercise":
                body = text
            elif section and extract.EXERCISE_SECTION.search(section):
                body = text
            else:
                body = extract.exercise_slice(text)
            if not body:
                continue
            for number, statement in extract.split_numbered(body):
                if kind == "exercise" and cls.sheet is not None:
                    eid = f"{cls.course_code or source_id}-w{cls.sheet:02d}-e{number}"
                else:
                    sec_num = None
                    if section:
                        m = re.match(r"\s*(\d+(?:\.\d+)*)", section)
                        sec_num = m.group(1) if m else None
                    eid = (f"{source_id}-{sec_num}-e{number}" if sec_num
                           else f"{source_id}-p{pno}-e{number}")
                if eid in used_eids:
                    eid = f"{eid}-p{pno}"
                if eid in used_eids:
                    eid = f"{eid}-{len(used_eids)}"
                used_eids.add(eid)
                ex_rows.append((eid, source_id, topic, course,
                                cls.sheet if kind == "exercise" else None,
                                str(number), "sheet" if kind == "exercise" else "book",
                                normalize.search_text(statement), statement, pno,
                                label_map.get(str(pno), str(pno)), section))
        if ex_rows:
            con.executemany(
                """INSERT OR IGNORE INTO exercises(id, source_id, topic, course, sheet, number, origin,
                                                   statement, display, page, page_label, section)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                ex_rows,
            )
            report.exercises += len(ex_rows)

    old_paths = {v["path"] for v in old.values()}
    for missing in sorted(old_paths - seen_paths):
        report.removed.append(missing)

    con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('built_at', ?)", (str(time.time()),))
    con.commit()
    con.close()
    os.replace(tmp, config.DB_PATH)
    try:
        live = db.connect(readonly=False)
        live.execute("PRAGMA journal_mode=WAL")
        live.close()
    except Exception:
        pass
    report.seconds = time.time() - started
    return report
