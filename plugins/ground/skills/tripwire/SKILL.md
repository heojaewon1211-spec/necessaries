---
name: tripwire
description: Use when a plan or a change depends on something in the repository staying true (a config value, a function signature, a flag, a file's existence), especially in long tasks or when several people or agents edit the same files.
---

# tripwire

Records an assumption as a small check. A hook repeats it after every edit and command, and tells you once if it stops being true.

```bash
python3 -S "${CLAUDE_PLUGIN_ROOT}/lang/ground.py" run --allow-run=git --allow-write="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/ground-state" "${CLAUDE_PLUGIN_ROOT}/tools/tripwire.gnd"
```

```
... add "requests time out after 30 s" contains src/client.py 'TIMEOUT\s*=\s*30'
... add "nothing uses the old API" lacks src/app.py 'legacy_call'
... add "the schema is untouched" same db/schema.sql
... add "no lockfile exists" missing uv.lock
... list
... drop 2
```

The forms are `contains`, `lacks` (FILE and REGEX), `same`, `exists`, `missing` (FILE). Paths are relative to the repository root. An assumption that is already false is refused, which is itself a useful answer.

Record only assumptions that would change your work if they broke. They stay with the project across sessions, so drop them when the work that needed them is done.
