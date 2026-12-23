---
name: ground-lang
description: Use when writing, reading, changing or debugging .gnd files, when the user mentions the Ground language, or when a script must keep unverified values visibly separate from verified ones.
---

# Ground

Ground is a small language that runs on Python. Print its short guide before writing any code in it. For more than a few lines, or to change an existing file, print `guide all` instead:

```bash
python3 -S "${CLAUDE_PLUGIN_ROOT}/lang/ground.py" guide
```

Then work in this order:

1. Write the `.gnd` file. Put logic in pure functions with `example` lines, and files, commands and output in `effect` functions.
2. `python3 -S "${CLAUDE_PLUGIN_ROOT}/lang/ground.py" test FILE.gnd` reports every static problem at once, then runs the examples.
3. `python3 -S "${CLAUDE_PLUGIN_ROOT}/lang/ground.py" run FILE.gnd [ARGS]`. Writing files, running programs and calling Python are refused until options such as `--allow-write=out --allow-run=git` stand before the file name; `needs FILE.gnd` lists them. Use only permissions the user has agreed to.

Write `guess VALUE because "REASON"` for any value you have not verified. Everything computed from it is marked in the output. Do not remove the mark with `settle` unless you hold real evidence.
