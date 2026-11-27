---
description: Record something confusing for later review
agent: study
---

Capture this as a gap in the register: $ARGUMENTS

1. If it points at a source, locate it exactly with `learn_find_statement` (or
   `learn_search`), and pass the pinned `source_id`, printed page and section.
   Verify any quote with `learn_verify_quote` first.
2. If the confusion is vague, ask me one narrowing question — "is it the
   functoriality, or why no retraction exists?" — and record that as `question`.
3. Call `learn_gap_add` with title, question, source, page, section, topic, course.

Do not explain it yet unless I ask. The point is to record it, not to resolve it
now.
