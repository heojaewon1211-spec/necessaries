---
name: green-cause
description: Use when a failing test, build, lint or type check has started passing and is about to be reported as fixed, or when asked how something was fixed or whether tests were changed to make them pass.
---

# green-cause

Follows each failing check in this session to the run where it passed and names what kind of change came in between.

```bash
python3 -S "${CLAUDE_PLUGIN_ROOT}/lang/ground.py" run --allow-run=git "${CLAUDE_PLUGIN_ROOT}/tools/green_cause.gnd"
```

| Verdict | What to do |
|---|---|
| `source changed` | Report the fix normally |
| `ONLY TESTS CHANGED` / `ONLY CONFIG CHANGED` | Check that the old expectation really was wrong. Say in the report that the check was changed, not the code, and why |
| `NOTHING CHANGED` | It is not fixed. The check is flaky or depends on the environment. Rerun it several times and report that |
| `NEVER RERUN` | A different command passed. Run the one that failed |
| `STILL FAILING` | Say so |
| `...shell commands that may write files` | A command may have changed files. Look at `git diff` before choosing one of the rows above |
