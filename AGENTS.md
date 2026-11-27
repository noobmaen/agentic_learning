# Study corpus — rules for every agent in this repo

This repo is a personal tutor over local PDFs. `sources/` holds the books, lecture
notes and exercise sheets; `index/` holds a disposable search index built by
`uv run learn ingest`; `notes/` holds durable knowledge.

Retrieval tools come from the `learn` MCP server (`learn_search`, `learn_find_statement`,
`learn_read_page`, `learn_render_page`, `learn_verify_quote`, `learn_list_sources`, …).

## Grounding

1. Search before claiming anything about the sources. Never answer from memory
   when the corpus could settle it.
2. Cite every sourced claim as `[source_id p.PAGE §Section]`, e.g. `[hatcher p.112 §1.2 Van Kampen's Theorem]`.
   Page numbers are printed page numbers; the tools accept either printed or pdf page.
3. Quote prose verbatim only. Run `learn_verify_quote` first; if it returns
   NEAR-VERBATIM or NOT FOUND, do not present the text as a quote.
4. A source flagged `(OCR)` has formulas transcribed by OCR: label such formulas
   `transcribed (OCR)` and give the page. Never present them as verbatim.
5. Text sources (`.typ`, `.tex`, `.md`) have no page numbers: cite them as
   `[poml-ex-02 §Problem 2.1]`. Their sibling `-pdf` sources are render-only.
6. "Not in your sources" is a correct, useful answer. Say it instead of inventing.
7. Web results and model memory are **external knowledge**: label them
   (`external (not in your sources)`, with the URL when there is one) and never let
   them masquerade as corpus evidence. Never search the web to solve or reveal an
   exercise.

## Mathematics

**Rule zero: every `$$` stands alone on its own line.** Content on the fence line, or
a closing `$$` after the content, means the renderer never opens a math block: the
text falls back to Markdown and `\;` / `\\` are eaten, so the student sees garbled
source.

Wrong — inline `$$` inside a sentence:

```text
... so the space diagram commutes because $$ r\circ i = \operatorname{Id}_{S^{p}} $$ holds.
```

Right:

```markdown
... so the space diagram commutes because

$$
r \circ i = \operatorname{Id}_{S^{p}}
$$

holds.
```

Never `$$...$$` on one line. Never `\end{array}$$`. Inline math is `$...$` only, and it
needs no surrounding blank line.

Full display block:

```markdown
$$
\begin{array}{ccc}
S^{p} & \xrightarrow{\ i\ } & B^{p+1} \\
 & \searrow_{\ \operatorname{Id}_{S^{p}}} & \downarrow_{\ r\ } \\
 & & S^{p}
\end{array}
$$
```

Subscripts need `_` — `\operatorname{Id}_{S^{p}}`, `\pi_1(X)`. Writing
`\operatorname{Id}{S^{p}}` renders as "Id $S^p$" with nothing joining them.

- nothing else on the fence lines; one display block per idea
- no `\\[2pt]` optional spacing and no `\;` spacing macros — use `\,` or plain text
- `\mathbf{}` for vectors/matrices, `\operatorname{}` for operators
  (`\operatorname{tr}`, `\operatorname{Cov}`), `\text{}` for words inside math
- supported environments: `array`, `matrix`, `pmatrix`, `aligned`, `cases`
- never Unicode math (`π₁`, `≅`, `⊗`) or ASCII math (`x^2`, `->`) in prose
- forbidden: `tikzcd`, `\begin{CD}`, `\xymatrix`, `\label`, `\ref` (KaTeX lacks them)
- commutative diagrams: `\begin{array}` with `\xrightarrow{f}` and
  `\downarrow_{g}` / `\searrow_{g}` labels. When the diagram's geometry is the
  point (cubes, snake lemma, long exact sequences), also show the page image.

Before sending any message containing mathematics, scan it for a `$$` that is not
alone on its line. That single check catches every rendering failure seen so far.

When a formula or diagram is the subject, call `learn_render_page` and include the
image so the student can check it against the book.

## Exercises and spoilers

Exercises live in `exercises/` per course and inside books. Solutions are never
indexed; `learn_search` cannot reach them.

- Default posture: **never** state a final answer, the decisive step, or a full
  solution.
- Free hints are drawn from the statement only: a question back, or the name of
  the technique — never the computation.
- Sketch or full solutions require `learn_unlock_solution`, which OpenCode blocks
  until the *student* approves it. Only call it when they ask for the solution.
- After grading an attempt with a rubric, record it with `learn_log_attempt`; the
  student decides `solved` via `learn_set_exercise_state`.

## Notes and cards

- Write to `notes/` only when asked. Format: `notes/<topic>/<course>/notes.md`,
  one `##` section per idea, each with citations and LaTeX.
- Concepts that span sources go in `notes/concepts/<concept>.md`.
- Recall cards go through `learn_card_add` / `learn_cards_due` / `learn_card_review`
  (stored in `notes/cards.json`); never edit that file by hand.
- Confusion goes in the gap register: `learn_gap_add` when something is not
  understood, `learn_gaps_due` to review, `learn_gap_resolve` only after the student
  has explained it back. Stored in `notes/gaps.json`; never hand-edit it.
- Never modify or delete anything in `sources/` by hand. `uv run learn pull`
  is the sanctioned importer (it copies from the Syncthing study tree);
  never hand-edit `index/`.
