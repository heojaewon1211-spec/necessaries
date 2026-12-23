import json
import os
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


class Language(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def go(self, src, *args, verb="run"):
        path = os.path.join(self.tmp.name, "p.gnd")
        with open(path, "w", encoding="utf-8") as f:
            f.write(src)
        return ground(*([verb] if isinstance(verb, str) else verb), path, *args, cwd=self.tmp.name)

    def out(self, src, *args):
        r = self.go(src, *args)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def fails(self, src, *needles, code=1):
        r = self.go(src)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        for n in needles:
            self.assertIn(n, r.stderr)

    def test_values_and_control_flow(self):
        self.assertEqual(self.out('var n = 0\nfor i, x in ["a", "b"]\n  n = n + i\nend for\nwhile n < 5 upto 9\n  n = n + 1\nend while\nshow n'), "5\n")
        self.assertEqual(self.out('show [1, 2, 3]\n  |> filter(x -> x > 1)\n  |> map(x -> x * 2)\n  |> join(",")'), "4,6\n")
        self.assertEqual(self.out('show 2 + 3 * 4 - 1\nshow not 1 == 2 and "a" not in ["b"]'), "13\ntrue\n")
        self.assertEqual(self.out('show "{"in {1 + 1}"} \\{x\\}"'), "in 2 {x}\n")

    def test_lambda_captures_values(self):
        self.assertEqual(self.out("let fs = []\nfor i in range(3)\n  push(fs, x -> x + i)\nend for\nshow map(fs, f -> f(10))"), "10\n11\n12\n")

    def test_failures_are_loud_and_handled_only_on_purpose(self):
        self.fails("let m = {port: 1}\nshow m.prt", "no key 'prt'", "did you mean `port`")
        self.assertEqual(self.out('let m = {a: 1}\nshow m.b ?? 7\nlet r = try read("nope")\nshow r.ok'), "7\nfalse\n")
        self.fails('show ("a" == 1) ?? true', "comparing text with number")

    def test_no_truthiness_no_endless_loop_no_endless_recursion(self):
        self.fails("let xs = [1]\nif xs\nend if", "len(x) > 0")
        self.fails("while true upto 10\n  let x = 1\nend while", "limit of 10")
        self.fails("fn f(x)\n  example f(1) is 1\n  return f(x)\nend f\nshow f(1)", "calls itself")

    def test_static_check_reports_everything_and_runs_nothing(self):
        self.fails('show "ran"\nfn f(x)\n  let y = lenn(x)\n  y = 2\n  show y\n  return y\nend f\nf(1, 2)',
                   "no-example", "did you mean `len`", "constant", "is an effect", "takes 1 argument", "nothing was run", code=2)
        self.assertNotIn("ran\n", self.go('show "ran"\nshow nope').stdout)

    def test_wrong_end_label(self):
        self.fails("if true\n  let a = 1\nend for", "end if")

    def test_examples(self):
        r = self.go('fn f(x)\n  example f(1) is 2\n  example f("a") fails\n  return number(x) + 2\nend f', verb="test")
        self.assertEqual(r.returncode, 1)
        self.assertIn("got 3, expected 2", r.stdout)
        self.assertIn("1 example(s) passed, 1 failed", r.stdout)

    def test_guess_follows_values(self):
        src = 'fn twice(x)\n  example twice(1) is 2\n  return x * 2\nend twice\nlet p = guess 10 because "unsure"\n'
        for use in ("show twice(p)", 'show "{p}"', "show [p]", "show len([p, 1])", "let m = {a: p}\nshow m.a", "show map([1], x -> x + p)",
                    'if p > 1\n  show "x"\nend if', "var z = 1\nif p > 1\n  z = 2\nend if\nshow z", "for i in range(p)\n  show i\nend for", 'show if p > 1 then 1 else 2'):
            self.assertIn("[guess 1]", self.out(src + use).split("\n\n")[0], use)
        self.assertNotIn("[guess", self.out(src + "show 5"))
        self.assertNotIn("[guess", self.out(src + 'show settle p by "conf says 10"'))
        self.fails(src + 'show settle p by ""', "evidence")
        self.assertEqual(self.go(src + "show p", verb=["run", "--strict"]).returncode, 3)

    def test_show_admits_what_it_cut(self):
        self.assertIn("997 of 1000 lines not shown", self.out("show range(1000) upto 3"))

    def test_use_shares_functions_and_constants(self):
        with open(os.path.join(self.tmp.name, "lib.gnd"), "w") as f:
            f.write("let K = 4\nfn k(x)\n  example k(1) is 5\n  return x + K\nend k")
        self.assertEqual(self.out('use "lib.gnd"\nshow k(1) + K'), "9\n")

    def test_python_bridge(self):
        self.assertEqual(self.out('show python("math.sqrt")(16)\nshow python("math.sqrt")(-1) ?? "bad"'), "4.0\nbad\n")

    def test_guide_and_readme_match_the_language(self):
        sys.path.insert(0, os.path.join(ROOT, "lang"))
        import ground as g
        from syntax import KEYWORDS
        with open(os.path.join(ROOT, "lang", "README.md"), encoding="utf-8") as f:
            readme = f.read()
        guide = ground("guide").stdout
        for name in list(g.B.PURE) + list(g.B.EFFECT):
            self.assertRegex(readme, rf"\b{name}\b")
            self.assertRegex(guide, rf"\b{name}\b")
        for word in KEYWORDS - {"true", "false", "none"}:
            self.assertRegex(readme, rf"`[^`]*\b{word}\b")
        block = guide.split("```")[1]
        with open(os.path.join(self.tmp.name, "lib.gnd"), "w") as f:
            f.write("let unused_constant = 1")
        r = self.go(block)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.go(block, verb="test").returncode, 0)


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
        r = ground("run", os.path.join(TOOLS, name + ".gnd"), *args, cwd=self.repo, env=self.env, stdin=stdin)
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
