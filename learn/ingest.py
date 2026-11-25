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
from . import config, db, extract, normalize, ocr, quality as quality_mod, textsrc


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
        if not p.is_file():
            continue
        if any(part.startswith(".") for part in p.parts):
            continue
        if p.suffix.lower() in (".pdf", ".typ", ".tex", ".md"):
            files.append(p)
    # text sources first, so they claim the clean ids and PDF siblings get -pdf
    files.sort(key=lambda f: (0 if f.suffix.lower() != ".pdf" else 1, str(f)))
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


def _existing() -> tuple[dict[str, dict], dict[str, dict]]:
    """(by_path, by_hash) views of the current index, for stable ids across rebuilds."""
    if not config.DB_PATH.exists():
        return {}, {}
    try:
        con = db.connect()
        rows = con.execute("SELECT id, sha256, path FROM sources").fetchall()
        con.close()
    except Exception:
        return {}, {}
    by_path: dict[str, dict] = {}
    by_hash: dict[str, dict] = {}
    for r in rows:
        entry = {"id": r["id"], "path": r["path"]}
        by_path[r["path"]] = entry
        if r["sha256"]:
            by_hash.setdefault(r["sha256"], entry)
    return by_path, by_hash


def build(force_ocr: bool = False, ocr_limit: int | None = None, only: str | None = None,
          workers: int = 4, verbose: bool = True, report_progress: bool = True) -> IngestReport:
    started = time.time()
    config.ensure_dirs()
    cfg = config.load_config()
    report = IngestReport()
    old_paths_map, old_hash_map = _existing()
    old = old_hash_map
    used_ids = {v["id"] for v in old_paths_map.values()}
    seen_hashes: dict[str, str] = {}

    files = discover()
    all_paths = {config.rel(f) for f in files}
    selected = [f for f in files if only in f.as_posix()] if only else files
    text_pairs = {(str(f.parent), f.stem) for f in files if f.suffix.lower() != ".pdf"}

    tmp = config.INDEX / "learn-build.db"
    for suffix in ("", "-wal", "-shm"):
        Path(str(tmp) + suffix).unlink(missing_ok=True)
    con = db.create(tmp)

    seen_paths: set[str] = set()
    used_eids: set[str] = set()

    for path in selected:
        t_source = time.time()
        rel_posix = config.rel(path)
        cls = classify_mod.classify(Path(rel_posix))
        sha = sha256_file(path)
        override = cfg.override(rel_posix)

        c_override = cfg.course(cls.course_dirname, cls.course)
        topic = override.topic or (c_override.topic if c_override else None) or cls.topic
        course = override.course if override.course is not None else cls.course
        kind = override.kind or cls.kind
        course_code = (c_override.code if c_override else None) or cls.course_code
        tags = [t for t in (c_override.topics if c_override else []) if t != topic]

        if sha in seen_hashes:
            prev_rel, prev_kind = seen_hashes[sha]
            if prev_kind == kind:
                report.duplicates.append(f"{rel_posix} (same content as {prev_rel})")
                seen_paths.add(rel_posix)
                continue
        seen_hashes[sha] = (rel_posix, kind)

        prev = old_paths_map.get(rel_posix) or old_hash_map.get(sha)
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
            hint = classify_mod.id_hint(path.name)
            while source_id in used_ids:
                if hint and hint != base and f"{base}-{hint}" not in used_ids:
                    source_id = f"{base}-{hint}"
                elif path.suffix.lower() != ".pdf" or f"{base}-pdf" in used_ids:
                    source_id = f"{base}-{n}"
                else:
                    source_id = f"{base}-pdf"
                n += 1
            used_ids.add(source_id)
            report.new.append(rel_posix)
        seen_paths.add(rel_posix)

        is_pdf = path.suffix.lower() == ".pdf"
        if is_pdf:
            raw = extract.pdf_text(path)
            raw_pages = extract.split_pages(raw)
            n_pages = max(1, len(raw_pages))
            qual = quality_mod.assess(str(path), raw, n_pages)
        else:
            raw = textsrc.load(path)
            raw_pages = [raw]
            n_pages = 1
            qual = quality_mod.Quality(
                verdict="text", reasons=["text source"], pages=1, chars_per_page=len(raw),
                thin_pages=0, unicode_per_1k=0.0, weak_per_1k=0.0, strong_per_1k=0.0,
                fonts=0, fonts_without_tounicode=0, math_fonts_unmapped=[],
            )

        policy = override.ocr or cfg.defaults.get("ocr", "auto")
        extraction = "text"
        if is_pdf and kind != "solution" and (policy == "always" or force_ocr):
            extraction = "ocr"
        elif is_pdf and kind != "solution" and policy == "auto" and qual.verdict == "ocr":
            extraction = "ocr"

        # Partly scanned decks: OCR only the pages that have no text layer.
        only_pages = None
        if extraction == "ocr":
            thin = [i for i, p in enumerate(raw_pages, start=1) if len(p.strip()) < 40]
            mangled = qual.strong_per_1k > 0.8 or qual.weak_per_1k > 4.0
            if not mangled and 0 < len(thin) < 0.6 * n_pages:
                only_pages = thin

        pages_text = raw_pages
        if extraction == "ocr":
            try:
                cached = ocr.ensure(
                    sha[:16], path, n_pages, workers=workers, limit=ocr_limit, only=only_pages,
                    progress=(lambda done, total: print(f"    ocr {source_id}: {done}/{total}", flush=True))
                    if verbose else None,
                )
                pages_text = [
                    cached.get(i, raw_pages[i - 1] if i - 1 < len(raw_pages) else "")
                    for i in range(1, n_pages + 1)
                ]
                if len(cached) >= n_pages or (only_pages and set(only_pages) <= set(cached)):
                    extraction = "ocr"
                    report.ocr.append(rel_posix)
                else:
                    extraction = "ocr-partial"
            except Exception as exc:
                print(f"    OCR failed for {rel_posix}: {exc}; using text layer", flush=True)
                extraction = "text"
                qual.reasons.append(f"ocr failed: {exc}")

        if is_pdf:
            labels = extract.page_labels(raw_pages, offset=override.page_offset)
        else:
            labels = {1: "doc"}
        label_map = {str(p): lab for p, lab in labels.items()}
        if override.page_label_start:
            for i in range(1, n_pages + 1):
                label_map.setdefault(str(i), str(override.page_label_start + i - 1))
        if is_pdf:
            sections = extract.outline(path)
            if not sections:
                sections = extract.header_sections(pages_text)
        else:
            sections = textsrc.sections_from_headings(pages_text[0])
        title = pdf_title(path)

        con.execute(
            """INSERT INTO sources(id, topic, topics, course, course_code, kind, title, path, sha256,
                                   pages, extraction, quality, page_labels, ingested_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                source_id, topic, ",".join(tags), course, course_code, kind, title, rel_posix, sha,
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

        # A Typst/LaTeX sibling carries exact math: keep the PDF only for
        # page rendering, so its garbled text never competes in search.
        if is_pdf and (str(path.parent), path.stem) in text_pairs:
            con.execute("UPDATE sources SET extraction='render-only' WHERE id=?", (source_id,))
            continue

        mode = "book" if not is_pdf else ("slide" if kind == "lecture" or qual.chars_per_page < 1200 else "book")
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
        if kind == "exercise" and not is_pdf:
            for number, statement in textsrc.split_problems(pages_text[0]) or []:
                eid = f"{source_id}-e{number}"
                if eid in used_eids:
                    eid = f"{eid}-2"
                used_eids.add(eid)
                ex_rows.append((eid, source_id, topic, course, cls.sheet, number, "sheet",
                                normalize.search_text(statement), statement, 1, "doc", None))
            if ex_rows:
                con.executemany(
                    """INSERT OR IGNORE INTO exercises(id, source_id, topic, course, sheet, number, origin,
                                                       statement, display, page, page_label, section)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    ex_rows,
                )
                report.exercises += len(ex_rows)
            continue_exercises = True
        else:
            continue_exercises = is_pdf and (str(path.parent), path.stem) in text_pairs
        # Sheets are split as whole documents (statements run across pages);
        # books are split per page, from a 'Problems' heading onward.
        if kind == "exercise" and is_pdf and not continue_exercises:
            joined = "\n\n".join(pages_text)
            for number, statement in extract.split_exercises(joined):
                pno = next((i for i, pt in enumerate(pages_text, start=1)
                            if statement[:40] and statement[:40] in pt), 1)
                eid = f"{course_code or source_id}-w{cls.sheet:02d}-e{number}" if cls.sheet is not None \
                    else f"{source_id}-e{number}"
                if eid in used_eids:
                    eid = f"{eid}-p{pno}"
                used_eids.add(eid)
                ex_rows.append((eid, source_id, topic, course, cls.sheet, str(number), "sheet",
                                normalize.search_text(statement), statement, pno,
                                label_map.get(str(pno), str(pno)),
                                extract.section_by_page(sections, pno)))
            continue_exercises = True

        for pno, text in enumerate(pages_text, start=1) if not continue_exercises else []:
            section = extract.section_by_page(sections, pno) if sections else None
            if section and extract.EXERCISE_SECTION.search(section):
                body = text
            else:
                body = extract.exercise_slice(text)
            if not body:
                continue
            for number, statement in (extract.split_exercises(body) if kind == "exercise" else extract.split_numbered(body)):
                if kind == "exercise" and cls.sheet is not None:
                    eid = f"{course_code or source_id}-w{cls.sheet:02d}-e{number}"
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

        if verbose:
            print(f"  [{time.time() - t_source:5.1f}s] {rel_posix}", flush=True)

    old_paths = set(old_paths_map)
    for missing in sorted(old_paths - all_paths):
        report.removed.append(missing)

    # A partial run (--only) must not drop the sources it did not touch:
    # copy their rows forward from the previous index.
    carry = [v["id"] for p, v in old_paths_map.items() if p in all_paths and p not in seen_paths]
    if carry and config.DB_PATH.exists():
        con.commit()
        prev = db.connect()
        for sid in carry:
            for table in ("sources",):
                row = prev.execute(f"SELECT * FROM {table} WHERE id=?", (sid,)).fetchone()
                if row:
                    cols = row.keys()
                    con.execute(
                        f"INSERT OR REPLACE INTO {table}({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                        tuple(row),
                    )
            pcols = ("source_id", "page", "page_label", "section", "para", "kind", "display", "search")
            con.executemany(
                f"INSERT INTO passages({','.join(pcols)}) VALUES ({','.join('?' * len(pcols))})",
                [tuple(r[c] for c in pcols) for r in prev.execute(
                    f"SELECT {','.join(pcols)} FROM passages WHERE source_id=?", (sid,))],
            )
            ecols = ("id", "source_id", "topic", "course", "sheet", "number", "origin",
                     "statement", "display", "page", "page_label", "section")
            con.executemany(
                f"INSERT INTO exercises({','.join(ecols)}) VALUES ({','.join('?' * len(ecols))})",
                [tuple(r[c] for c in ecols) for r in prev.execute(
                    f"SELECT {','.join(ecols)} FROM exercises WHERE source_id=?", (sid,))],
            )
            con.executemany(
                "INSERT INTO solutions(exercise_id, level, text, origin, created_at) VALUES (?,?,?,?,?)",
                [tuple(r) for r in prev.execute(
                    "SELECT exercise_id, level, text, origin, created_at FROM solutions"
                    " WHERE exercise_id IN (SELECT id FROM exercises WHERE source_id=?)", (sid,))],
            )
        prev.close()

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
