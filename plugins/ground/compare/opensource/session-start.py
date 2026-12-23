# From superpowers hooks/session-start: puts a skill into the start of a session.
import json
import os

with open(os.environ["PLUGIN_DIR"] + "/skills/using-superpowers/SKILL.md", encoding="utf-8") as f:
    skill = f.read().strip()
context = f"<EXTREMELY_IMPORTANT>\nYou have superpowers.\n\n**Below is the full content of your 'superpowers:using-superpowers' skill - your introduction to using skills. For all other skills, use the 'Skill' tool:**\n\n{skill}\n</EXTREMELY_IMPORTANT>"
given = os.environ.get
if given("CURSOR_PLUGIN_ROOT"):
    out = {"additional_context": context}
elif given("MUSE_PLUGIN_ROOT") or (given("CLAUDE_PLUGIN_ROOT") and not given("COPILOT_CLI")):
    out = {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context}}
else:
    out = {"additionalContext": context}
print(json.dumps(out, ensure_ascii=False))
