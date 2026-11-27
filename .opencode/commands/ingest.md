---
description: Index new or changed PDFs in `sources/`, then report the result.
agent: study
---

Run `uv run learn ingest` with bash. Report: files added/changed/removed, anything
OCR'd, anything that fell back to the text layer, and the final passage/exercise
counts. If a source looks misclassified, say which one and why; suggest
`uv run learn layout` if paths are outside the canonical layout.
