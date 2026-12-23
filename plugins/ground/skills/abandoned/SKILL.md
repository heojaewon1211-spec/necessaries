---
name: abandoned
description: Use when resuming after context was compacted, writing a handoff, starting another attempt at a problem that resisted earlier fixes, or when asked what was already tried.
---

# abandoned

Lists code you wrote in this session and later took out, with the failure seen before each removal. It reads the full session log, including the part before any compaction.

```bash
python3 -S "${CLAUDE_PLUGIN_ROOT}/lang/ground.py" run --allow-run=git "${CLAUDE_PLUGIN_ROOT}/tools/abandoned.gnd"
```

Before a new attempt, compare it with this list. If it matches an entry, say what is different this time, or choose another approach. In a handoff, include the entries with their failures.

The failure shown is the last one before the removal. It is usually the reason, not always.
