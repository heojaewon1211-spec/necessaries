---
name: reader-gap
description: Use when writing a final report, summary, PR description or handoff after a long session, especially for a reader who does not code, or when the user says a reply was confusing or used unknown terms.
---

# reader-gap

Finds file names, code names and labels in a draft that the user has never been shown.

```bash
python3 -S "${CLAUDE_PLUGIN_ROOT}/lang/ground.py" run --allow-run=git "${CLAUDE_PLUGIN_ROOT}/tools/reader_gap.gnd" DRAFT_FILE
```

Write the draft to a file in the scratchpad directory first, then run the command on it.

For each name listed as new to the reader: say what it is where it first appears, replace it with a plain description, or remove it. Names under **appear nowhere in the session** may also be mistakes, so check that they exist.
