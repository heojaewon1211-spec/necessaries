---
name: read-coverage
description: Use when about to say a file was reviewed, that nothing else in it matters, or that no other problems exist; after reviewing or editing long files read in parts; or when asked whether a whole file was read.
---

# read-coverage

Shows which lines of a file have been in front of you in their current form, by comparing the file with everything tools returned in this session.

```bash
python3 -S "${CLAUDE_PLUGIN_ROOT}/lang/ground.py" run --allow-run=git "${CLAUDE_PLUGIN_ROOT}/tools/read_coverage.gnd" [FILE...]
```

With no files it covers the files changed since HEAD.

Read the ranges listed as **never seen** before making a claim about the whole file. If you leave some unread, name the ranges in the report instead of saying the file was reviewed.

Lines changed after you read them count as unseen. A line identical to one seen in another file counts as seen, so a high figure is an upper bound. Reads made by subagents are not counted.
