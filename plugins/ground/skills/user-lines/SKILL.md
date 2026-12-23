---
name: user-lines
description: Use when the user had uncommitted work before the session and files were rewritten, moved, reverted, stashed or reset, before committing, or when the user says some of their changes disappeared.
---

# user-lines

Compares the uncommitted lines that existed when the session began with the files now, and prints the ones that are gone.

```bash
python3 -S "${CLAUDE_PLUGIN_ROOT}/lang/ground.py" run --allow-run=git "${CLAUDE_PLUGIN_ROOT}/tools/user_lines.gnd"
```

Lines that are gone and were not part of what the user asked to change must be put back: the output holds their full text. Lines you replaced as part of the request are fine; mention them. `now in FILE` means the line was moved.

The snapshot is made by this plugin's session-start hook. It holds text files under 1 MB, up to 5000 lines each, and leaves out the content of files that look like secrets.
