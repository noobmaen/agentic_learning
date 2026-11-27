"""Command line: ingest, doctor, layout, search, exercises."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from . import cards, classify, config, db, extract, ingest, ocr, quality, sync, tools


def cmd_ingest(args) -> int:
    report = ingest.build(
        force_ocr=args.force_ocr, ocr_limit=args.ocr_limit, only=args.only, workers=args.workers
    )
    print(report.summary())
    return 0


def cmd_ocr(args) -> int:
    config.ensure_dirs()
    row = db.source(args.source)
    if not row:
        print(f"unknown source {args.source}", file=sys.stderr)
        return 1
    pdf = config.SOURCES / row["path"]
    cached = ocr.ensure((row["sha256"] or row["id"])[:16], pdf, row["pages"], workers=args.workers, limit=args.limit,
                        progress=lambda d, t: print(f"  {d}/{t}", flush=True))
    print(f"{len(cached)}/{row['pages']} pages cached under {config.OCR_DIR / ((row['sha256'] or row['id'])[:16])}")
    print("run `uv run learn ingest` to rebuild the index with OCR text")
    return 0


def cmd_doctor(args) -> int:
    if not config.DB_PATH.exists():
        print("no index yet — run `uv run learn ingest`", file=sys.stderr)
        return 1
    rows = db.sources()
    lines = ["| source | kind | pages | extraction | verdict | chars/pg | mangled/1k | math/1k | labels | notes |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    warn = 0
    for r in rows:
        q = json.loads(r["quality"] or "{}")
        reasons = list(q.get("reasons") or [])
        try:
            labels = json.loads(r["page_labels"] or "{}")
        except Exception:
            labels = {}
        coverage = 100 * len(labels) / max(1, r["pages"] or 1)
        if coverage < 60 and r["kind"] in ("book", "reference"):
            reasons.append("few printed page numbers detected — citations fall back to pdf pages")
        ocr_key = (r["sha256"] or r["id"])[:16]
        ocr_pages = len(list((config.OCR_DIR / ocr_key).glob("p*.md"))) if (config.OCR_DIR / ocr_key).exists() else 0
        if r["extraction"] != "text" or q.get("verdict") in ("warn", "ocr"):
            warn += 1
        if ocr_pages and r["extraction"] != "ocr":
            reasons.append(f"ocr cached {ocr_pages}/{r['pages']} pages, run ingest")
        lines.append(
            f"| `{r['id']}` | {r['kind']} | {r['pages']} | {r['extraction']} | {q.get('verdict','?')} | "
            f"{q.get('chars_per_page',0)} | {q.get('weak_per_1k',0)} | {q.get('unicode_per_1k',0)} | "
            f"{coverage:.0f}% | {'; '.join(reasons)} |"
        )
    text = "\n".join(lines)

    misplaced = []
    indexed = {r["path"] for r in rows}
    for path in ingest.discover():
        rel = config.rel(path)
        cls = classify.classify(Path(rel))
        if cls.canonical != rel:
            misplaced.append((rel, cls.canonical))
        if rel not in indexed:
            text += f"\n\nnot indexed: `{rel}`"
    if misplaced:
        text += "\n\n### outside canonical layout\n" + "\n".join(f"- `{a}` → `{b}`" for a, b in misplaced)

    st = db.stats()
    print(text)
    print(f"\n{st['sources']} sources · {st['pages']} pages · {st['passages']} passages · {st['exercises']} exercises")
    print(f"{warn} source(s) flagged for attention")
    if args.report:
        out = config.INDEX / "doctor.md"
        out.write_text(text + "\n", encoding="utf-8")
        print(f"report → {out}")
    return 0


def cmd_layout(args) -> int:
    files = ingest.discover()
    moves = []
    courses = set()
    for path in files:
        rel = config.rel(path)
        cls = classify.classify(Path(rel))
        if cls.canonical != rel:
            moves.append((rel, cls.canonical))
        if cls.course:
            courses.add((cls.topic, cls.course))
    if not moves:
        print("layout is canonical")
        return 0
    for src, dst in moves:
        print(f"  {src}\n    → {dst}")
    if args.check:
        return 1
    if not args.apply:
        print(f"\n{len(moves)} move(s). Re-run with --apply (dry run only).")
        return 0
    for src, dst in moves:
        s, d = config.SOURCES / src, config.SOURCES / dst
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(s), str(d))
        print(f"moved {src} → {dst}")
    for topic, course in sorted(courses):
        for sub in ("lectures", "exercises"):
            (config.SOURCES / topic / course / sub).mkdir(parents=True, exist_ok=True)
    print("done — run `uv run learn ingest`")
    return 0


def cmd_search(args) -> int:
    print(tools.search(args.query, scope=args.scope, value=args.value, limit=args.limit))
    return 0


def cmd_find(args) -> int:
    print(tools.find_statement(args.quote, scope=args.scope, value=args.value))
    return 0


def cmd_quote(args) -> int:
    print(tools.verify_quote(args.quote, source_id=args.source))
    return 0


def cmd_sources(args) -> int:
    print(tools.list_sources())
    return 0


def cmd_stats(args) -> int:
    print(json.dumps(db.stats(), indent=2))
    return 0


def cmd_page(args) -> int:
    print(tools.read_page(args.source, args.page))
    return 0


def cmd_exercises(args) -> int:
    print(tools.list_exercises(course=args.course, topic=args.topic, sheet=args.sheet))
    return 0


def _pull_courses():
    con = db.connect()
    rows = con.execute(
        "SELECT DISTINCT topic, course FROM sources WHERE course IS NOT NULL AND course != '' ORDER BY topic, course"
    ).fetchall()
    con.close()
    return sync.courses_from_rows(rows)


def _print_plan(plan, semester: str, root, show_imported: bool = False) -> None:
    print(f"semester: {semester}   root: {root}")
    new = plan.by_action("new")
    revised = plan.by_action("revised")
    if new:
        print(f"\n== new ({len(new)})")
        for i in new:
            print(f"  + {i.dest.relative_to(config.SOURCES).as_posix()}")
            print(f"      <- {i.rel}")
    if revised:
        print(f"\n== revised ({len(revised)})")
        for i in revised:
            print(f"  ~ {i.rel}  (content differs from {i.dest.name})")
    for action, label in (("ambiguous", "ambiguous course"), ("no_course", "no such course in repo"),
                          ("unscoped", "unscoped (not in a course folder)"), ("no_kind", "no lecture/exercise folder")):
        items = plan.by_action(action)
        if items:
            print(f"\n== {label} ({len(items)})")
            for i in items[:12]:
                extra = ""
                if i.options:
                    extra = "  options: " + ", ".join(o.slug for o in i.options)
                print(f"  - {i.rel}{extra}")
            if len(items) > 12:
                print(f"  … {len(items) - 12} more")
    skipped = plan.by_action("skipped_dir") + plan.by_action("skipped_type")
    if skipped:
        counts: dict[str, int] = {}
        for i in skipped:
            counts[i.note] = counts.get(i.note, 0) + 1
        print("\n== skipped: " + ", ".join(f"{n} ({k})" for k, n in sorted(counts.items())))
    imported = plan.by_action("imported")
    if show_imported:
        print(f"\n== already imported ({len(imported)})")
    elif imported:
        print(f"\nalready imported: {len(imported)}")


def cmd_pull(args) -> int:
    cfg = config.load_config()
    root = Path(args.root or cfg.sync.get("root") or "~/Sync/studium").expanduser()
    semester = args.semester or cfg.sync.get("semester") or "auto"
    if semester == "auto":
        semester = sync.newest_semester(root) or ""
    if not semester or not (root / semester).exists():
        print(f"no semester folder found under {root} (pass --semester)", file=sys.stderr)
        return 1

    courses = _pull_courses()
    if not courses:
        print("no ingested courses yet — run `uv run learn ingest` first", file=sys.stderr)
        return 1
    remembered = {slug: o.sync_dir for slug, o in cfg.courses.items() if o.sync_dir}
    plan = sync.build_plan(root, semester, config.SOURCES, courses, remembered,
                           skip_dirs=cfg.sync.get("skip_dirs") or [])

    if args.interactive:
        for item in plan.by_action("ambiguous"):
            folder = item.rel.split("/")[0]
            print(f"\n{item.rel}\n  course folder: {folder}")
            for n, c in enumerate(item.options, start=1):
                print(f"    {n}. {c.topic} / {c.slug}")
            choice = input("   map to which course? (number, or enter to skip) ").strip()
            if choice.isdigit() and 1 <= int(choice) <= len(item.options):
                c = item.options[int(choice) - 1]
                sync.mirror_to_config(c.slug, folder, config.CONFIG_PATH)
                remembered[c.slug] = folder
                print(f"   remembered: {folder} -> {c.slug}")
        plan = sync.build_plan(root, semester, config.SOURCES, courses, remembered,
                               skip_dirs=cfg.sync.get("skip_dirs") or [])

    _print_plan(plan, semester, root, show_imported=args.verbose)

    if not args.apply:
        if plan.by_action("new"):
            print("\ndry run — re-run with --apply to copy, -i to resolve differences")
        return 0

    copied, skipped = sync.apply(plan, interactive=args.interactive)
    print(f"\ncopied {copied} file(s), skipped {skipped}")
    if copied and args.ingest:
        report = ingest.build(verbose=True)
        print(report.summary())
    elif copied:
        print("run `uv run learn ingest` to index them")
    return 0


def cmd_gaps(args) -> int:
    if args.add:
        print(tools.gap_add(args.add, question=args.question or "", source_id=args.source or "",
                            page=args.page or "", topic=args.topic or "", course=args.course or ""))
    elif args.resolve:
        print(tools.gap_resolve(args.resolve, args.text or ""))
    elif args.review:
        print(tools.gap_review(args.review, args.grade))
    elif args.due:
        print(tools.gaps_due(topic=args.topic))
    else:
        print(tools.gaps_open(topic=args.topic))
    return 0


def cmd_cards(args) -> int:
    if args.review:
        print(tools.card_review(args.review, args.grade or 2))
    else:
        print(tools.cards_due())
        print(f"\n{cards.summary()}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="learn", description="Local study tutor index")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("ingest", help="index sources/ (incremental by content hash, OCR cached)")
    p.add_argument("--force-ocr", action="store_true", help="OCR every source")
    p.add_argument("--ocr-limit", type=int, default=None, help="cap pages OCR'd this run")
    p.add_argument("--only", default=None, help="only paths containing this string")
    p.add_argument("--workers", type=int, default=4)
    p.set_defaults(func=cmd_ingest)

    p = sub.add_parser("ocr", help="pre-OCR one source")
    p.add_argument("source")
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--workers", type=int, default=4)
    p.set_defaults(func=cmd_ocr)

    p = sub.add_parser("doctor", help="extraction quality and layout report")
    p.add_argument("--report", action="store_true", help="also write index/doctor.md")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("layout", help="check or apply canonical folder layout")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--check", action="store_true")
    p.set_defaults(func=cmd_layout)

    p = sub.add_parser("search", help="BM25 search")
    p.add_argument("query")
    p.add_argument("--scope", default="all", choices=["all", "topic", "course", "source"])
    p.add_argument("--value", default=None)
    p.add_argument("--limit", type=int, default=8)
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("find", help="locate a statement near-verbatim")
    p.add_argument("quote")
    p.add_argument("--scope", default="all", choices=["all", "topic", "course", "source"])
    p.add_argument("--value", default=None)
    p.set_defaults(func=cmd_find)

    p = sub.add_parser("quote", help="verify a quote before citing it")
    p.add_argument("quote")
    p.add_argument("--source", default=None)
    p.set_defaults(func=cmd_quote)

    p = sub.add_parser("sources", help="list indexed sources")
    p.set_defaults(func=cmd_sources)

    p = sub.add_parser("stats", help="corpus statistics")
    p.set_defaults(func=cmd_stats)

    p = sub.add_parser("page", help="print one page")
    p.add_argument("source")
    p.add_argument("page")
    p.set_defaults(func=cmd_page)

    p = sub.add_parser("exercises", help="list exercises")
    p.add_argument("--course", default=None)
    p.add_argument("--topic", default=None)
    p.add_argument("--sheet", type=int, default=None)
    p.set_defaults(func=cmd_exercises)

    p = sub.add_parser("pull", help="import new lectures/exercises from the Sync tree")
    p.add_argument("--root", default=None, help="Sync root (default from sources.toml [sync])")
    p.add_argument("--semester", default=None, help="e.g. WS2026; default newest")
    p.add_argument("--apply", action="store_true", help="actually copy (default: dry run)")
    p.add_argument("-i", "--interactive", action="store_true", help="ask about ambiguous mappings and revisions")
    p.add_argument("--ingest", action="store_true", help="run ingest after copying")
    p.add_argument("-v", "--verbose", action="store_true", help="also list already-imported files")
    p.set_defaults(func=cmd_pull)

    p = sub.add_parser("gaps", help="open gaps / add / review / resolve")
    p.add_argument("--add", default=None, help="capture a gap")
    p.add_argument("--question", default=None, help="the specific thing that is unclear")
    p.add_argument("--source", default=None)
    p.add_argument("--page", default=None)
    p.add_argument("--topic", default=None)
    p.add_argument("--course", default=None)
    p.add_argument("--due", action="store_true")
    p.add_argument("--review", default=None)
    p.add_argument("--grade", type=int, default=2)
    p.add_argument("--resolve", default=None)
    p.add_argument("--text", default=None, help="how it resolved")
    p.set_defaults(func=cmd_gaps)

    p = sub.add_parser("cards", help="due recall cards / review")
    p.add_argument("--review", default=None)
    p.add_argument("--grade", type=int, default=2)
    p.set_defaults(func=cmd_cards)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
