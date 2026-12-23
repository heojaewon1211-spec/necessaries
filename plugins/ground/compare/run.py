"""The tools in Ground against the same tools in plain Python: python3 run.py [ROUNDS]
Makes a small git repository and a made-up session of 4000 log rows, checks that both print the same, then times them in turns."""
import io
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
import tokenize

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
PAIRS = {"start": [], "user_lines": [], "read_coverage": [], "literal_origin": ["--all"]}


def world(d):
    repo, config = os.path.join(d, "repo"), os.path.join(d, "config")
    os.makedirs(repo)
    os.makedirs(os.path.join(config, "projects", "p"))
    git = lambda *a: subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True)
    git("init", "-q")
    for i in range(20):
        with open(os.path.join(repo, f"m{i}.py"), "w") as f:
            f.write("".join(f"def f{i}_{j}(x):\n    return x + {j}\n\n" for j in range(60)))
    git("add", "-A")
    git("-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "commit", "-qm", "x")
    for i in range(6):
        with open(os.path.join(repo, f"m{i}.py"), "a") as f:
            f.write("".join(f"LIMIT_{i}_{j} = {i * 1000 + j * 7 + 3001}  # added\n" for j in range(5)))
    with open(os.path.join(config, "projects", "p", "s1.jsonl"), "w") as f:
        for n in range(2000):
            path = os.path.join(repo, f"m{n % 20}.py")
            with open(path) as g:
                body = g.read()[:1500]
            inp = {"command": f"cat m{n % 20}.py | head -{n}"} if n % 3 else {"file_path": path, "old_string": "a", "new_string": f"value = {n * 13}\nother = {n}"}
            f.write(json.dumps({"type": "assistant", "timestamp": "2026-01-01T00:00:00.000Z", "message": {"content": [{"type": "text", "text": f"step {n}"}, {"type": "tool_use", "id": str(n), "name": "Bash" if n % 3 else "Edit", "input": inp}]}}) + "\n")
            f.write(json.dumps({"type": "user", "timestamp": "2026-01-01T00:00:01.000Z", "message": {"content": [{"type": "tool_result", "tool_use_id": str(n), "content": body}]}}) + "\n")
    return repo, {**os.environ, "CLAUDE_CONFIG_DIR": config, "CLAUDE_CODE_SESSION_ID": "s1", "GROUND_TRAIL": ""}, config


def command(lang, name, config):
    if lang == "python":
        return ["python3", "-S", os.path.join(HERE, name + ".py"), *PAIRS[name]]
    return ["python3", "-S", os.path.join(PLUGIN, "lang", "ground.py"), "run", "--allow-run=git", "--allow-write=" + os.path.join(config, "ground-state"), os.path.join(PLUGIN, "tools", name + ".gnd"), *PAIRS[name]]


def code_only(path):
    """Characters of code, without comments, examples, docstrings and indentation."""
    with open(path, encoding="utf-8") as f:
        src = f.read()
    if path.endswith(".py"):
        src = re.sub(r'\A""".*?"""', "", src, flags=re.S)
    return sum(len(t) for t in (line.strip() for line in src.split("\n")) if t and not t.startswith(("#", "example ")))


def main():
    rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 15
    with tempfile.TemporaryDirectory() as d:
        repo, env, config = world(os.path.realpath(d))
        saved = os.path.join(config, "ground-state", "s1", "start.json")
        print(f"{'':15} {'Python':>8} {'Ground':>8}  ms, median of {rounds}")
        for name in PAIRS:
            took, said = {"python": [], "ground": []}, {}
            for n in range(rounds + 1):
                for lang in took:
                    if name == "start" and os.path.exists(saved):
                        os.unlink(saved)
                    t = time.perf_counter()
                    r = subprocess.run(command(lang, name, config), cwd=repo, env=env, input='{"session_id": "s1"}', capture_output=True, text=True, encoding="utf-8")
                    took[lang].append((time.perf_counter() - t) * 1000)
                    said[lang] = r.returncode, r.stdout, r.stderr
                    if name == "start":
                        with open(saved, encoding="utf-8") as f:
                            said[lang] += (json.load(f)["files"],)
            same = said["python"] == said["ground"]
            p, g = (statistics.median(v[1:]) for v in took.values())
            print(f"{name:15} {p:8.1f} {g:8.1f}  {'same result' if same else 'DIFFERENT'}")
            if not same:
                print(said)
    p, g = (sum(code_only(os.path.join(place, n + end)) for n in PAIRS) for place, end in ((HERE, ".py"), (os.path.join(PLUGIN, "tools"), ".gnd")))
    print(f"code of the four tools: Python {p} characters, Ground {g}")


main()
