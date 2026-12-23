# From superpowers task-brief: cuts one task, with the plan's header, out of a plan.
import re
import sys


def level(line):
    return len(re.match("#+", line)[0])


def task_id(line):
    m = re.match(r"#+[ \t]+Task[ \t]+([A-Za-z0-9]+(?:\.[A-Za-z0-9]+)*)", line)
    return m[1] if m and re.search("[0-9]", m[1]) else ""


def fences(rows):
    """Which lines are in a code block, and where a block that never closes begins."""
    inside, mark, start, hides = [], "", -1, False
    for i, line in enumerate(rows):
        if not mark:
            m = re.match(r" {0,3}(?:(`{3,})[^`]*$|(~{3,}))", line)
            if m:
                mark, start, hides = m[1] or m[2], i, False
        elif re.match(r" {0,3}(`{3,}|~{3,})[ \t]*$", line) and line.strip().startswith(mark):
            mark, start, hides = "", -1, False
        if mark and re.match(r"#+[ \t]+Task[ \t]", line):
            hides = True
        inside.append(bool(mark))
    return inside, start, hides


def header(rows, inside, n):
    """What comes before the first task, without the note to workers."""
    kept, quote = [], False
    for i, line in enumerate(rows):
        if not inside[i] and re.match(r"#+[ \t]+(Chunk|Phase|Wave|Stage|Part|Milestone|Batch|Group)([ \t]+[0-9IVXivxA-Za-z]+|[ \t]*(:|—|–|-))", line):
            break
        if not inside[i] and (re.match(r">[ \t]*\*\*For agentic workers:\*\*", line) or quote and line.startswith(">")):
            quote = True
            continue
        after, quote = quote, False
        if after and not line.strip() and (not kept or not kept[-1].strip()):
            continue
        kept.append(line)
    while kept and not kept[0].strip():
        kept.pop(0)
    while kept and re.match(r"(---)?[ \t]*$", kept[-1]):
        kept.pop()
    if not kept:
        return []
    return ["> **From the plan header.** Its Global Constraints bind this task. The", "> rest is context for the whole plan, not work for this task: your", f"> requirements are the Task {n} section after the line of dashes.", ""] + kept + ["", "---", ""]


if len(sys.argv) != 4:
    sys.exit("usage: task-brief PLAN_FILE TASK_NUMBER OUTFILE")
plan, n, out = sys.argv[1:]
with open(plan, encoding="utf-8") as f:
    rows = f.read().splitlines()
inside, start, hides = fences(rows)
ids = ["" if inside[i] else task_id(line) for i, line in enumerate(rows)]
tasks = [i for i, id in enumerate(ids) if id]
brief = []
depth = 0  # of the heading of this task; 0 outside it
begun = -1
stopped = False
for i, line in enumerate(rows):
    if ids[i]:
        part = depth and level(line) > depth and ids[i].startswith(n) and re.match("[A-Za-z.]", ids[i][len(n):])
        if not part:
            depth = level(line) if ids[i] == n else 0
            if depth:
                if begun < 0:
                    brief += header(rows[:tasks[0]], inside, n)
                begun = i
    elif depth and not inside[i] and (begun == tasks[-1] or i > tasks[-1]) and re.match(r"#+[ \t]+[^ \t]", line) and level(line) <= depth:
        print(f"task-brief: Task {n} is the plan's last task; its brief ends before the plan-level heading \"{line}\", and the plan from that heading on is in no brief")
        depth = 0
        stopped = True
    if depth:
        brief.append(line)

where = f"the code fence opened at line {start + 1} of {plan} never closes"
if hides and (depth or stopped):
    sys.exit(f"{where}, so no Task heading after it can be seen; close that fence in the plan and rerun")
if not brief:
    sys.exit(f"task {n} not found in {plan} (no heading matching 'Task {n}')")
if start >= 0 and depth:
    print(f"task-brief: warning: {where}; it hides no Task heading, so this brief is complete")
with open(out, "w", encoding="utf-8") as f:
    f.write("\n".join(brief) + "\n")
print(f"wrote {out}: {len(brief)} lines")
