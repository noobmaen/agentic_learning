# Agentic Learning

A local study tutor over my own PDFs. Drop books, lecture notes and exercise sheets in
`sources/`, index them once, then talk to OpenCode: grounded answers with page
citations, LaTeX for all mathematics, Socratic quizzing, and exercise hints that
never spoil the solution.

## How it works

- **`sources/`** — the corpus (gitignored). Layout is a hint, not a requirement.
- **`index/learn.db`** — SQLite FTS5 index built by `learn ingest`. Disposable:
  delete it and rebuild. Contains no solutions.
- **`notes/`** — durable knowledge: notes, recall cards, gaps, exercise history.
- **`learn/`** — Python package: extraction, quality routing, OCR, index, MCP server.
- **`.opencode/skills/study/SKILL.md`** — the tutoring protocol.
- **`AGENTS.md`** — rules every agent in this repo follows.

Retrieval is deterministic code; reasoning, teaching and note-taking are the agent.
The MCP server is registered in `opencode.jsonc` and starts automatically.

Sessions open in the **Study** agent (`.opencode/agents/study.md`): read-only except
`notes/`, shell limited to `uv run learn …`, no subagents, only the study skill. Code
work happens in **Build** — Shift+Tab, or `opencode run --agent build`.

## Quickstart

```sh
uv sync
uv run learn ingest                 # index sources/
uv run learn doctor                 # extraction quality + layout report
opencode                            # then: /recap, /ask …, /quiz, /exercise
```

Use the **web UI** (`opencode pair`) if you want rendered math; the TUI shows raw
LaTeX.

## Corpus layout

```
sources/
  topology/
    books/hatcher_algebraic_topology.pdf
    books/edelcomp.pdf
    ma-inf-1323-computational-topology/
      lectures/*.pdf
      exercises/sheet01.pdf sheet02.pdf …
  category theory/
    books/riehl_context.pdf
  machine-learning/
    ma-inf-4111-principles-of-machine-learning/
      lectures/*.pdf
      exercises/poml-ex-01.pdf poml-ex-01.typ …
  sensor-fusion/
    ma-inf-3310-introduction-to-sensor-data-fusion/{lectures,exercises}
```

**Topic vs course.** The folder is where you would look for the material; the
course is the administrative container. A course goes under the topic of its
*primary* subject, and touching other subjects is expressed as a tag:

```toml
[courses."ma-inf-3109-quantum-algorithms"]
code = "qa"
topics = ["sensor-fusion"]     # also found via search(scope="topic", value="sensor-fusion")
```

A course with no natural home goes in `sources/other/<course>/` with an explicit
`topic` override; nothing is ever un-indexable.

**Text sources beat PDFs.** If a `.typ`, `.tex` or `.md` file sits next to a PDF
with the same stem, the text file supplies the indexed text (exact mathematics)
and the PDF is kept as `render-only` for page images. Typst math is converted to
LaTeX.

`uv run learn layout` prints the moves needed to reach this layout;
`--apply` performs them. IDs are content-hashed, so citations in notes survive
moves and renames.

## Commands

| | |
|---|---|
| `/ingest` | index new/changed PDFs |
| `/pull` | import new lectures/exercises from the Syncthing tree |
| `/ask …` | grounded answer with citations |
| `/quiz …` | Socratic quiz, one question at a time |
| `/recap` | cards due, gaps due, open exercises, shaky claims |
| `/gap …` | record a confusing theorem/section for later review |
| `/gaps` | open gaps with citations, oldest first |
| `/page <source> <page>` | show and explain a page |
| `/exercise …` | work a problem without spoilers (sheets and book problems) |
| `/note …` | append a note entry and/or a recall card |

CLI equivalents: `uv run learn {ingest,doctor,layout,search,find,quote,sources,stats,page,exercises,cards,ocr}`.

## Exercise spoilers

Solutions are never in the search index. Sketch and full solutions require
`learn_unlock_solution`, which OpenCode blocks behind an approval prompt on every
call and logs to `notes/<topic>/<course>/exercises.json`. Free hints are derived
from the statement only. Grading is rubric-based (there are no reference solutions
in the corpus) and advisory; `solved` is your call.

## Pulling from the Syncthing study tree

Course material lives in `~/Sync/studium/<semester>/<course>/…`; this repo keeps
copies for the courses it knows about.

```sh
uv run learn pull                 # dry run: what would be imported
uv run learn pull --apply         # copy new lectures and exercise sheets
uv run learn pull -i --apply      # resolve ambiguous courses / revisions
uv run learn pull --apply --ingest
```

Matching is tried in order: remembered `sync_dir` in `sources.toml`, module code
(`MA-INF 1323` ↔ `ma-inf-1323-…`), then title tokens — a course only matches when
its words are a subset of the repo course's words, so *principles of deep learning*
does not get filed under *principles of machine learning*. `-i` lets you assign a
folder once; the choice is remembered.

Never imported: `abgaben/` hand-ins, loose files at the semester root (timetables),
`.zip`/`.xopp`/`.html`, and any course that has no folder in the repo. Files already
present by content hash are skipped; a same-slot file with different content is
reported as *revised* and only replaced when you say so.

## Extraction quality

`learn doctor` reports, per source, how well the text layer survives: unmapped
math fonts and mangled operator density. Sources whose TeX symbol fonts lack a
`ToUnicode` map decode as plausible ASCII (`W` for `:`, `7!` for `↦`) and are
routed to Mistral OCR automatically, cached per page under `index/ocr/`.

Force or forbid it per source in `sources.toml`:

```toml
[sources.diecktop]
alias = "dieck"
ocr = "always"
```

## Environment

- Python ≥ 3.11 via `uv`
- poppler (`pdftotext`, `pdftoppm`, `pdffonts`, `pdfinfo`)
- a Mistral API key for OCR: `MISTRAL_API_KEY`, or the key stored by
  `opencode auth login mistral`

## Notes on design

- Math is KaTeX: `$...$` inline, `$$...$$` display. **Display fences must stand
  alone on their own line** — a fence glued to `\end{array}` silently degrades the
  block to escaped text (the `\;`/`\\` get eaten). Diagrams are `array` +
  `\xrightarrow`/`\downarrow`; render the PDF page when the geometry matters.
- Page numbers are **printed** page numbers, not PDF offsets, detected from
  headers/footers and validated across the document.
- Search normalizes mathematics, so `π₁(S¹)`, `pi_1 of S1` and `\pi_1` find each
  other; display text stays verbatim for quoting.
- Duplicate files (same hash) are indexed once.
- `index/` is rebuilt atomically, so you can ingest while a session is open.

## License

MIT — see [LICENSE](LICENSE).
