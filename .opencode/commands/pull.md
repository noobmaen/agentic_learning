---
description: Import new lecture and exercise files from the Syncthing study tree
agent: study
---

Import new course material, following this order:

1. Run `uv run learn pull` (dry run). Summarise by group: new, revised, ambiguous,
   no matching course, unscoped, skipped. Mention the semester and root it used.
2. If anything is ambiguous or revised, propose `-i` and what you would choose —
   but do not apply without my confirmation.
3. On confirmation, run `uv run learn pull --apply --ingest` (add `-i` when I asked
   to resolve differences interactively) and report what was copied and indexed.

Never hand-copy files into `sources/`: `learn pull` is the only sanctioned importer.
