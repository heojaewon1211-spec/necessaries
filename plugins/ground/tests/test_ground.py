import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GROUND = os.path.join(ROOT, "lang", "ground.py")
TOOLS = os.path.join(ROOT, "tools")


def ground(*args, cwd=None, env=None, stdin=""):
    return subprocess.run([sys.executable, GROUND, *args], cwd=cwd, env={**os.environ, **(env or {})}, input=stdin, capture_output=True, text=True, encoding="utf-8")


def commands():
    """The commands exactly as the skills and hooks give them, permissions included."""
    with open(os.path.join(ROOT, "hooks", "hooks.json"), encoding="utf-8") as f:
        texts = [h["command"] for group in json.load(f)["hooks"].values() for g in group for h in g["hooks"]]
    for d in os.listdir(os.path.join(ROOT, "skills")):
        with open(os.path.join(ROOT, "skills", d, "SKILL.md"), encoding="utf-8") as f:
            texts.append(f.read())
    return {m[2]: m[1] for t in texts for m in re.finditer(r'(python3 -S "[^"\n]*" run [^\n]*/tools/(\w+)\.gnd")', t)}


COMMANDS = commands()


class Tools(unittest.TestCase):
    """The tools against a real git repository and a transcript in Claude Code's format."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = os.path.join(os.path.realpath(self.tmp.name), "repo")
        self.config = os.path.join(self.tmp.name, "config")
        os.makedirs(os.path.join(self.config, "projects", "p"))
        os.makedirs(self.repo)
        self.log = os.path.join(self.config, "projects", "p", "s1.jsonl")
        self.env = {"CLAUDE_CONFIG_DIR": self.config, "CLAUDE_CODE_SESSION_ID": "s1", "GROUND_TRAIL": ""}
        self.git("init", "-q")
        self.put("app.py", "def start():\n    return listen()\n\ndef stop():\n    return close_all()\n")
        self.git("add", "-A")
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "commit", "-qm", "x")
        self.n = 0

    def git(self, *a):
        subprocess.run(["git", *a], cwd=self.repo, check=True, capture_output=True)

    def put(self, path, body):
        full = os.path.join(self.repo, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(body)
        return full

    def row(self, **d):
        with open(self.log, "a", encoding="utf-8") as f:
            f.write(json.dumps(d) + "\n")

    def user(self, text):
        self.row(type="user", origin={"kind": "human"}, message={"role": "user", "content": text})

    def say(self, text):
        self.row(type="assistant", message={"content": [{"type": "text", "text": text}]})

    def call(self, name, inp, result="", error=False, start=None, end=None):
        self.n += 1
        stamp = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t if t is not None else 0))
        self.row(type="assistant", timestamp=stamp(start), message={"content": [{"type": "tool_use", "id": str(self.n), "name": name, "input": inp}]})
        self.row(type="user", timestamp=stamp(end), message={"content": [{"type": "tool_result", "tool_use_id": str(self.n), "content": result, "is_error": error}]})

    def tool(self, name, *args, stdin="", code=0):
        line = COMMANDS[name] + " " + " ".join(map(shlex.quote, args))
        r = subprocess.run(["sh", "-c", line], cwd=self.repo, env={**os.environ, **self.env, "CLAUDE_PLUGIN_ROOT": ROOT}, input=stdin, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        return r.stdout

    def test_every_example_in_every_tool(self):
        for f in sorted(os.listdir(TOOLS)):
            r = ground("test", os.path.join(TOOLS, f))
            self.assertEqual(r.returncode, 0, f + "\n" + r.stdout + r.stderr)

    def test_literal_origin(self):
        self.user("listen on 7443 please")
        self.call("Bash", {"command": "cat conf"}, "limit: 3750")
        self.call("Bash", {"command": "curl https://api.acme.io/v9"}, "cannot reach https://api.acme.io/v9", True)
        body = "PORT = 7443\nLIMIT = 3750\nTIMEOUT = 4200\nURL = 'https://api.acme.io/v9'\n"
        path = self.put("conf.py", body)
        self.call("Write", {"file_path": path, "content": body}, "wrote")
        self.call("Bash", {"command": "cat conf.py"}, body)
        out = self.tool("literal_origin", "--all")
        none, rest = out.split("ONLY ECHOED")
        self.assertIn("4200", none.split("NO ORIGIN")[1])
        self.assertNotIn("7443", none)
        self.assertIn("https://api.acme.io/v9", rest.split("SOURCED")[0])
        self.assertRegex(rest.split("SOURCED")[1], r"7443.*the user's message")
        self.assertRegex(rest.split("SOURCED")[1], r"3750.*cat conf")

    def test_the_log_of_this_project_wins(self):
        self.call("Read", {"file_path": "app.py"}, "def start():\n    return listen()\n\ndef stop():\n    return close_all()")
        mine = os.path.join(self.config, "projects", "".join(c if c.isalnum() else "-" for c in self.repo))
        os.makedirs(mine)
        os.rename(self.log, os.path.join(mine, "s1.jsonl"))
        self.say("a newer log of another project")
        self.assertIn("100% seen", self.tool("read_coverage", "app.py"))

    def test_read_coverage(self):
        self.call("Read", {"file_path": "app.py"}, "     1\tdef start():\n     2\t    return listen()")
        out = self.tool("read_coverage", "app.py")
        self.assertIn("never seen: 4-5", out)
        self.assertIn("60% seen", out)

    def test_green_cause(self):
        self.call("Bash", {"command": "pytest -q"}, "1 failed", True)
        self.call("Edit", {"file_path": "/r/tests/test_app.py", "old_string": "1", "new_string": "2"})
        self.call("Bash", {"command": "pytest -q 2>&1 | tail -2"}, "1 passed")
        self.assertIn("ONLY TESTS CHANGED  <-  pytest -q", self.tool("green_cause"))

    def test_start_bystander_and_user_lines(self):
        self.put("app.py", "def start():\n    return listen()\n\ndef stop():\n    log('mine')\n    return close_all()\n")
        self.put("notes.txt", "my idea\nsecond idea\n")
        self.put(".env", "KEY=topsecret\n")
        self.tool("start", stdin=json.dumps({"session_id": "s1"}))
        state = os.path.join(self.config, "ground-state", "s1", "start.json")
        with open(state) as f:
            self.assertNotIn("topsecret", f.read())
        self.assertEqual(os.stat(state).st_mode & 0o077, 0)
        self.assertIn("0 lost lines", self.tool("user_lines"))
        now = time.time()
        lock = self.put("side.lock", "x")
        mine = self.put("new.py", "x = 1\n")
        self.call("Write", {"file_path": mine, "content": "x = 1\n"})
        self.call("Bash", {"command": "npm install"}, "ok", start=now - 5, end=now + 5)
        out = self.tool("bystander")
        self.assertRegex(out, r"side\.lock  <- changed during: npm install")
        self.assertIn("1 NOT ACCOUNTED FOR", out)
        self.assertIn("notes.txt", out.split("before the session began")[1])
        os.remove(lock)
        self.git("checkout", "app.py")
        self.put("notes.txt", "second idea\n")
        out = self.tool("user_lines")
        self.assertIn("log('mine')", out)
        self.assertIn("- my idea", out)
        self.assertNotIn("- second idea", out)

    def test_user_lines_without_snapshot(self):
        self.assertIn("cannot be answered", self.tool("user_lines", code=1))

    def test_reader_gap(self):
        self.user("why is retry_limit wrong?")
        self.say("I will look at the `Loader`.")
        self.call("Bash", {"command": "ls"}, "src/pool.py")
        out = self.tool("reader_gap", stdin="`retry_limit` in `Loader` was reset by `src/pool.py` and madeUp.")
        self.assertIn("the user used 1, 1 were in earlier replies, 2 are new", out)

    def test_abandoned(self):
        path = os.path.join(self.repo, "app.py")
        self.call("Edit", {"file_path": path, "old_string": "x", "new_string": "cache = build()\ncache.warm_up()"})
        self.call("Bash", {"command": "pytest"}, "E   RecursionError: too deep\n1 failed", True)
        self.call("Edit", {"file_path": path, "old_string": "cache = build()\ncache.warm_up()", "new_string": ""})
        out = self.tool("abandoned")
        self.assertIn("2 of 2 new lines", out)
        self.assertIn("RecursionError: too deep", out)

    def hook(self, **d):
        out = self.tool("after_tool", stdin=json.dumps({"session_id": "s1", **d}))
        return json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else ""

    def bash(self, cmd, out):
        return self.hook(tool_name="Bash", tool_input={"command": cmd}, tool_response={"stdout": out, "stderr": ""})

    def test_hook_misleading_output(self):
        self.assertIn("pipefail", self.bash("pytest | tail -1", "warnings"))
        self.assertIn("cut off", self.bash("rg foo | head -1", "a"))
        self.assertIn("same here", self.bash("cat x 2>/dev/null", ""))
        self.assertEqual(self.bash("ls", "a"), "")

    def test_hook_edit_circles(self):
        path = os.path.join(self.repo, "app.py")
        said = []
        before = "A\n"
        for body in ("B\n", "A\n", "B\n", "C\n"):
            self.put("app.py", body)
            said.append(self.hook(tool_name="Edit", tool_input={"file_path": path}, tool_response={"originalFile": before}))
            before = body
        self.assertEqual([bool(s) for s in said], [False, False, True, False])

    def test_tripwire(self):
        self.tool("tripwire", "add", "stop closes everything", "contains", "app.py", r"close_all\(\)")
        self.tool("tripwire", "add", "nope", "contains", "app.py", "zzz", code=1)
        self.assertEqual(self.bash("ls", "a"), "")
        self.put("app.py", "def stop(): pass\n")
        self.assertIn("stop closes everything", self.bash("ls", "a"))
        self.assertEqual(self.bash("ls", "a"), "", "a broken assumption is reported once")
        self.assertIn("BROKEN", self.tool("tripwire", "list"))
        self.tool("tripwire", "drop", "1")
        self.assertIn("no tripwires", self.tool("tripwire", "list"))


if __name__ == "__main__":
    unittest.main()
