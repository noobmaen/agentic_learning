# ai_learning

A personal tutor over my own PDFs. Drop books, lecture notes and exercise sheets in
`sources/`, index them once, then talk to OpenCode: grounded answers with page
citations, LaTeX for all mathematics, Socratic quizzing, and exercise hints that
never spoil the solution.

## How it works

- **`sources/`** — the corpus (gitignored). Layout is a hint, not a requirement.
- **`index/learn.db`** — SQLite FTS5 index built by `learn ingest`. Disposable:
  delete it and rebuild. Contains no solutions.
- **`notes/`** — durable knowledge: notes, recall cards, exercise history.
- **`learn/`** — Python package: extraction, quality routing, OCR, index, MCP server.
- **`.opencode/skills/study/SKILL.md`** — the tutoring protocol.
- **`AGENTS.md`** — rules every agent in this repo follows.

Retrieval is deterministic code; reasoning, teaching and note-taking are the agent.
The MCP server is registered in `opencode.jsonc` and starts automatically.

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
    books/diecktop.pdf
    ma-inf-1323-computational-topology/
      lectures/*.pdf
      exercises/sheet01.pdf sheet02.pdf …
  machine-learning/
    ma-inf-4111-principles-of-machine-learning/lectures/*.pdf
  sensor-fusion/…
```

`uv run learn layout` prints the moves needed to reach this layout;
`--apply` performs them. IDs are content-hashed, so citations in notes survive
moves and renames.

## Commands

| | |
|---|---|
| `/ingest` | index new/changed PDFs |
| `/ask …` | grounded answer with citations |
| `/quiz …` | Socratic quiz, one question at a time |
| `/recap` | cards due, open exercises, shaky claims |
| `/page <source> <page>` | show and explain a page |
| `/exercise …` | work a problem without spoilers |
| `/note …` | append a note entry and/or a recall card |

CLI equivalents: `uv run learn {ingest,doctor,layout,search,find,quote,sources,stats,page,exercises,cards,ocr}`.

## Exercise spoilers

Solutions are never in the search index. Sketch and full solutions require
`learn_unlock_solution`, which OpenCode blocks behind an approval prompt on every
call and logs to `notes/<topic>/<course>/exercises.json`. Free hints are derived
from the statement only. Grading is rubric-based (there are no reference solutions
in the corpus) and advisory; `solved` is your call.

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

- Page numbers are **printed** page numbers, not PDF offsets, detected from
  headers/footers and validated across the document.
- Search normalizes mathematics, so `π₁(S¹)`, `pi_1 of S1` and `\pi_1` find each
  other; display text stays verbatim for quoting.
- Duplicate files (same hash) are indexed once.
- `index/` is rebuilt atomically, so you can ingest while a session is open.
