# Notes

Durable knowledge, written only when you ask (`/note`).

```
notes/
  <topic>/<course>/notes.md        explanations, cited, LaTeX
  <topic>/<course>/exercises.json  practice state (managed by the learn tools)
  concepts/<concept>.md            cross-source ideas, with a Sources line
  cards.json                       recall cards + spaced-repetition schedule
  gaps.json                        confusion register (open → explained back → resolved)
```

Format for entries:

```markdown
## Claim or idea
[source p.PAGE §Section] states ...
$$ ... $$
**My words:** ...
**Open question:** ...
```

Written by the study skill; safe to edit by hand, but do not hand-edit
`exercises.json`, `cards.json` or `gaps.json` (the MCP tools own their format).

The three JSON state files are gitignored: decision history, schedules and
confusion notes stay local, while the markdown notes are versioned.
