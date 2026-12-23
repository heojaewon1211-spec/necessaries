---
name: bystander
description: Use when about to commit or summarise changes after running installers, formatters, generators, migrations or test suites, or when git status shows files nobody remembers changing.
---

# bystander

Separates changed files you edited or named from files that changed as a side effect, and names the command that was running at the time.

```bash
python3 -S "${CLAUDE_PLUGIN_ROOT}/lang/ground.py" run --allow-run=git "${CLAUDE_PLUGIN_ROOT}/tools/bystander.gnd"
```

For each file under **NOT ACCOUNTED FOR**, look at its diff and then keep it on purpose and mention it, or leave it out of the commit. Revert it only if a command of yours produced it.

Never revert or commit files listed as **changed before the session** or changed **outside any command**: those are the user's. Mention them instead.

The command is found from the file's modification time, so a file touched by several commands shows only the last.
