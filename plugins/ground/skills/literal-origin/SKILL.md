---
name: literal-origin
description: Use when finishing a change that added concrete values (URLs, ports, versions, model names, environment variable names, IDs, hashes, timeouts, limits), before committing or reporting it, or when asked where a value came from or whether something was made up.
---

# literal-origin

Lists the concrete values in the diff and where each one first appeared in this session: the user's message, a tool result, or nowhere.

```bash
python3 -S "${CLAUDE_PLUGIN_ROOT}/lang/ground.py" run --allow-run=git "${CLAUDE_PLUGIN_ROOT}/tools/literal_origin.gnd" [--base REV] [--tests] [--all]
```

For every value under **NO ORIGIN**, do one of these:

| The value is | Do |
|---|---|
| A fact about the outside world (endpoint, version, model name, setting name, limit) | Look it up now in docs, the installed package or the running service, and correct it if it is wrong |
| Your own choice (timeout, page size, retry count) | Keep it, and tell the user you chose it |
| Neither checkable nor yours to choose | Ask the user, or say in the report that it is unverified |

**ONLY ECHOED** means a command that already contained the value printed it back, as in `grep 8080` or an error quoting the URL. Read that output again: a match in a file is evidence, an echo in an error is not.

A value split across strings or built at run time is not seen.
