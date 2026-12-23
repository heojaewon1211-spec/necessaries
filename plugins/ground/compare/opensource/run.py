"""Four tools of superpowers (MIT, Jesse Vincent): the original in Bash, Python and Ground.

Same input for all three, in a new folder. Compares what they give, how long they
take and how long the code is. python3 run.py [ROUNDS]
"""
import json
import os
import random
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
GROUND = [sys.executable, "-I", "-S", os.path.join(HERE, "..", "..", "lang", "ground.py")]
ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 15
work = tempfile.mkdtemp()
os.chdir(work)


def put(path, text):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def sh(*cmd):
    subprocess.run(cmd, check=True, capture_output=True)


# A skill, a repository with 30 commits, an npm whose 7th test leaves a file, and plans.
with open(HERE + "/original/using-superpowers.md", encoding="utf-8") as f:
    put("plugin/skills/using-superpowers/SKILL.md", f.read())
shutil.copytree(os.path.join(HERE, "original"), "plugin/hooks")
sh("git", "init", "-q")
for i in range(30):
    put(f"src/file{i % 5}.txt", "".join(f"line {j} of {i if j % 9 == 0 else 0}\n" for j in range(200)))
    sh("git", "add", "src")
    sh("git", "-c", "user.name=a", "-c", "user.email=a@example.com", "-c", "commit.gpgsign=false", "commit", "-qm", f"change {i}\n\nwhy {i}")
for i in range(8):
    put(f"tests/{'deep/' if i % 2 else ''}t{i}.test.ts", "")
put("bin/npm", '#!/bin/sh\ncase "$2" in *t5.test.ts) touch -d 2026-01-01 leftover;; *t1.test.ts) exit 1;; esac\n')
os.chmod("bin/npm", 0o755)
os.environ["PATH"] = work + "/bin:" + os.environ["PATH"]
os.environ.update(CLAUDE_PLUGIN_ROOT=work + "/plugin", PLUGIN_DIR=work + "/plugin")
r = random.Random(3)
PIECES = ["# Plan", "## Global Constraints", "text", "", "---", "> **For agentic workers:** do", "> more", "### Task 1: a", "### Task 2: b", "#### Task 2.1: c", "#### Task 2a", "## Task 10", "### Task 3",
          "```", "```python", "~~~", "````", "   ```", "## Rollout", "# End", "## Phase 1: x", "- [ ] step", "  # Task 1 no", "### Task list", "## Part - y"]
for i in range(60):
    put(f"plans/{i}.md", "\n".join(r.choice(PIECES) for _ in range(r.randint(3, 40))) + "\n")
put("plans/big.md", "# Plan\n\n> **For agentic workers:** x\n\n**Goal:** y\n\n---\n\n" + "".join(f"### Task {i}: part\n\n" + "- [ ] step\n```python\n# Task 1 in code\n```\n" * 40 for i in range(1, 40)))
os.environ["XDG_CACHE_HOME"] = work + "/cache"


def run(kind, name, args, allow=()):
    file = f"{HERE}/original/{name}" if kind == "Bash" else f"{HERE}/{name}.{'py' if kind == 'Python' else 'gnd'}"
    if kind == "Bash":
        args = {"review-package": ["plans/big.md"]}.get(name, []) + args
        cmd = ["bash", work + "/plugin/hooks/session-start"] if name == "session-start" else ["bash", file]
    else:
        cmd = [sys.executable, "-S", file] if kind == "Python" else [*GROUND, "run", *allow, file]
    for left in ("leftover", "out.md"):
        if os.path.exists(left):
            os.unlink(left)
    t = time.perf_counter()
    p = subprocess.run(cmd + args, capture_output=True, text=True)
    ms = (time.perf_counter() - t) * 1000
    made = open("out.md", encoding="utf-8").read() if os.path.exists("out.md") else None
    out = p.stdout
    if name == "session-start":
        out = json.loads(out)
    elif name == "task-brief":        # the notes go to stderr in the original
        out = re.findall("^wrote .*", out, re.M)
    elif name == "find-polluter":     # `ls` pads differently on other systems, and its order is find's
        out = out.strip()
    return ms, (p.returncode != 0, out, made if p.returncode == 0 else None), p.stderr


TOOLS = [("session-start", [[]], ()),
         ("find-polluter", [["leftover", "tests/**/*.test.ts"], ["nothing", "./tests/**/*.test.ts"]], ("--allow-run=npm,ls",)),
         ("review-package", [["HEAD~20", "HEAD", "out.md"], ["HEAD", "HEAD", "out.md"], ["nope", "HEAD", "out.md"]], ("--allow-run=git", "--allow-write=out.md")),
         ("task-brief", [["plans/big.md", "20", "out.md"]] + [[f"plans/{i}.md", n, "out.md"] for i in range(60) for n in ("1", "2")], ("--allow-write=out.md",))]
KINDS = ("Bash", "Python", "Ground")
print(f"{'':16}{'Bash':>8}{'Python':>8}{'Ground':>8}  ms, median of {ROUNDS}   characters without comments   same result")
for name, cases, allow in TOOLS:
    different = []
    for args in cases:
        got = {k: run(k, name, args, allow) for k in KINDS}
        for k in KINDS[1:]:
            if got[k][1] != got["Bash"][1]:
                different.append((k, args))
                if "-v" in sys.argv:
                    print(k, args, got[k], got["Bash"], sep="\n")
    times = {k: [] for k in KINDS}
    for _ in range(ROUNDS):
        for k in KINDS:
            times[k].append(run(k, name, cases[0], allow)[0])
    size = []
    for k in KINDS:
        with open(f"{HERE}/original/{name}" if k == "Bash" else f"{HERE}/{name}.{'py' if k == 'Python' else 'gnd'}", encoding="utf-8") as f:
            size.append(len("".join(x for x in f if not re.match(r"\s*(#|$|example )", x))))
    print(f"{name:16}" + "".join(f"{statistics.median(times[k]):8.1f}" for k in KINDS) + "   " + "".join(f"{x:8}" for x in size) + f"   {len(cases) * 2 - len(different)}/{len(cases) * 2}", different[:4] or "")
shutil.rmtree(work)
