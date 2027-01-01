# Ground in one page

Ground is Python, except for what this page says. A word you know from Python means the same here, or does not exist and the error names the right one.

`ground test FILE` (finds every problem, runs the examples), `ground run FILE [ARGS]`, `ground check --json FILE`, `ground -c 'show 1 + 1'`. All problems are listed at once, each with a `fix:` line, so write the program straight away and let it tell you. Exit codes: 0 fine, 1 failed while running, 2 problems found and nothing ran.

A program is short: statements at the top level, no `main`, functions only for what is used twice or needs an example. This one is complete:

```
let rows = read_csv("hours.csv") as [{name: text, hours: number 0..80} by name]
show "total: {sum(rows, r -> r.hours)}, long days: {count(rows, r -> r.hours > 8)}"
```

It stops, and says where, when a column is missing, an hour is not a number or outside 0 to 80, a name is there twice, or there are no rows. The rest of the language:

```
let LIMIT = 3                            # cannot change
var total = 0                            # can change
total += 1

fn area(w: number, h: number = 1) -> number   # kinds and defaults are optional
  example area(2, 3) is 6                # a function without `effect` needs at least one example
  example area(2) is 2
  return w * h
end area                                 # `end` repeats what it closes

fn discounted(price: number 0.., percent: number 0..100) -> number
  ensures result >= 0 and result <= price   # must hold for every input; `ground test` tries hundreds
  example discounted(200, 25) is 150
  example discounted(200, 250) fails     # out of range
  return price * (1 - percent / 100)
end discounted

fn first_number(s)
  example first_number("a 42") is 42
  example first_number("none") fails     # an expected failure
  return number(match(s, '\d+').text)
end first_number

fn report(path) effect                   # effect: may use files, commands, show; so may the top level
  show area(h: 2, w: 5)                  # named arguments
  let port = guess 8080 because "common default, not confirmed"
  show "http://localhost:{port}"         # prints with [guess 1] and explains it at the end
  let conf = read(path) ?? ""           # ?? gives a default when something fails
  if conf matches 'port=8080'
    show settle port by conf             # evidence removes the mark
  elif conf == ""
    show "no config"
  else
    show "another port"
  end if
  for i, row in lines(conf)              # list: index, item.  map: key, value.  or just one name
    show "{i}: {row.trim()}"             # x.f(a) means f(x, a)
  end for
  var n = 0
  while n < LIMIT upto 100               # every while states its limit
    n += 1
  end while
  show range(1000) upto 5                # says how many lines it left out (default 200)
end report

report("app.conf")
```

## Distrust what you read

Data from files, commands and arguments can be wrong. The program must stop, or say so in its output, instead of giving a normal-looking answer.

```
shape Row = {name: text, hours: number 0..80, day: date, team: "red" | "blue", note: text?} where hours > 0 or note != none

let rows = read_csv("hours.csv") as [Row by name]   # texts become numbers, no name twice; the error names the row and column
require sum(rows, r -> r.hours) <= 400, "more hours than the team has"
let first = only(filter(rows, r -> r.day == "2026-01-02"))  # fails when there is none, or two
let top = max_by(rows, r -> r.hours)                # fails when two share the first place
let conf = read_json("conf.json") as {port: int 1..65535, tags: [text]}
let shares = read_json("shares.json") as {*: number 0..100}   # any keys, every value within the limits
let percent = args()[0] as number 0..100            # outside the limits the program stops
```

- State the kind of everything you read, in place or with a `shape` when it is long or used twice, with the limits of each number at both ends. Take the limits from the task, not from what is possible at all: the age of an employee is `int 14..80`, not `int 0..130`. A price is `number 0.01..`. `x as KIND` converts and checks, `let x: KIND = ...` only checks.
- A text with a fixed form has it as its kind, and the whole text must fit: `lines(read("mails.txt")) as [text '\S+@\S+']`. Lines with values in them are read with a pattern behind the kind, one `( )` for each value, in order, over the whole line: `lines(out) as [{name: text, used: int 0..100} '(\S+) used (\d+)%']`, `lines(read("parcels.txt")) as [number 0.. '\S+ (\S+) kg']`.
- Check a unit instead of dropping it: `match(line, '^(\S+) kg$').groups[0] as number 0..`.
- State what must hold between the parts of one item with `where`, in place or in a shape: `read_json("trip.json") as {start: date, end: date} where start <= end`. It sees the parts and the pure built-ins.
- `require` what must hold between items: parts that make up a whole (`sum(...) == 100`). `where` behind a `let` does the same: `let shares = read_json("shares.json") as {*: number 0..100} where sum(values(shares)) == 100`. When there is one row per something, say so: `[Row by item]`.
- A result has limits too: what is left, saved or elapsed is not negative. `let left: number 0.. = budget - spent` stops when the data makes no sense. When you forget it, Ground prints a `note:` on the error output if two amounts that are never negative leave less than zero, or if the file or command whose `lines` you take is empty. The program goes on. A stated kind (`let change: number = a - b`) or `?? []` says that it is fine.
- Do not use `??` to replace bad data with a normal value. Let it stop, or show what was skipped.

## What differs from Python

- `show x` prints. A list prints one item per line. There is no `print`.
- Conditions must be true or false: `len(xs) > 0`, `s != ""`, `x != none`.
- Different kinds cannot be compared or added: `number(s) == 1`, `"{a}{b}"`.
- A missing key, file or match **fails** and stops the program unless `??` or `try` handles it. `try x` gives `{ok, value, reason}`. Using the wrong kind is a bug, not a failure, and cannot be handled.
- `"..."` fills in `{expr}` (`"{}"` and `"{"` alone are plain text) and knows `\n \t \" \\ \{ \}`. `'...'` is raw: use it for regular expressions.
- `+ - * / // %`, `+= -= *= /=`, `and or not`, `in`, `not in`. No `**`, no chained comparisons.
- `if c then a else b` is the expression form. Put it in parentheses inside a larger expression.
- Python's `a if c else b`, `[f(x) for x in xs if c]`, `{k: v for x in xs}`, `s.startswith(p)`, `s.endswith(p)`, `s.strip()`, `True False None` and `f"..."` are understood too.
- `x -> x + 1` and `(a, b) -> a + b` are short functions. They hold one expression.
- `require condition, "message"` stops with a message. In a function it states what the caller must give, and `ensures condition` states what the function gives back, as `result`.
- `use "lib.gnd"` at the top brings in the functions and `let` values of a file next to this one.
- A name is defined once per function: change a `var` with `=`. A variable may share its name with a built-in: `let lines = lines(s)` works, and `lines(x)` still calls the built-in. `fn` only at the top level, and a value is given back only by `return`.
- `xs[0]`, `xs[-1]`, `xs[1:3]`, `m.key`, `m["key"]`, `m.key = 1`. Lists and maps are shared when assigned, not copied.
- Kinds: `text number int bool date time list map function any`, `[text]` for a list of texts, `text?` for text or none, `number 0..100`, `int 0..`, `"yes" | "no"`, `text '\w+@\w+'`, `{name: text, age: int 0..}`, `{*: number 0..}` for a map with any keys, `[Row by name]`, and names given with `shape Name = KIND` at the top of the file. A `date` is text like `2026-12-31`, a `time` like `09:30`. They work for parameters, results, `let`, `var` and after `as`. A misspelt part of a shape is found before the program runs.

## Built-in functions

The value worked on always comes first, so `f(x, a)` and `x.f(a)` are the same.

Pure
- Text: `len text trim lower upper lines split(s, sep) join(list, sep) replace(s, old, new) starts(s, x) ends(s, x) repeat(s, n) slice`, `find(s, part)` gives the position or -1. `split(s)` splits on spaces, `split(s, "")` into characters.
- Regular expressions: `s matches 're'` is true or false, `match(s, 're')` gives `{text, groups, at}` or fails, `match_all(s, 're')` gives a list of those, `match_replace(s, 're', new)`, `escape(s)`. Also `glob_match(path, pattern)`.
- Numbers: `number(text)` or fails, `abs round(n, digits) range(to) range(from, to)`, `min max` of a list or of several values
- Lists: `push(list, x)` changes the list. The rest return new ones: `map filter any all sort(list, x -> key) unique reverse`
- `sum(list)`, `sum(list, x -> number)`, `count(list, x -> condition)`
- One item or a clear answer, else a failure: `only(list)`, `max_by(list, x -> key)`, `min_by(list, x -> key)`, `key_by(list, x -> key)` (map; no key twice)
- Maps: `keys values has(map, key)`, `group_by(list, x -> key)`, `count_by(list, x -> key)`
- Other: `kind(x) hash(text) json_parse(text) json_text(x) csv_parse(text, sep) csv_text(rows) basename dirname path_join(a, b) relative(path, base)`
- Dates: `add_days(date, n) days_between(from, to)` (fails when they are the wrong way round), `weekday(date)`, `seconds("09:30")` since midnight or `seconds("2026-12-31T09:30:00")` since 1970, and the effect `today()`

Effect. Writing files, running programs, using the network and calling Python (except `math`) need permission from the command line: `ground run --allow-write=out --allow-run=git --allow-net=example.com --allow-python=statistics FILE`. `ground needs FILE` lists what a program would use, what it guesses, and the options for it. Do not add a permission the user has not agreed to. A refusal is not a failure: `??` and `try` do not catch it.

Examples of `effect` functions run in a made-up world, never on real files: `example report("s.csv") shows "free: 2" with {"s.csv": "row,state\n1,free\n2,free"}`. `is` looks at the result, `shows` at what was printed, `fails` expects a failure. Behind `with`: `"name": "text"` is a file (a list or map becomes JSON), `"$ git status": "clean"` what a command prints, `"$ git push": {code: 1, err: "why"}` one that fails, `"https://example.com/a": "text"` an address, `"$TOKEN": "x"` an environment variable, and `today: "2026-05-01"`, `now: 0`, `stdin: "text"`, `args: ["a"]`. What is not named is not there.

`together(urls, u -> fetch(u))` is `map` that waits for all at the same time, for commands and addresses. Plain computing is shared between processors without it.
- Files: `read(path) read_json(path) read_csv(path, sep) write(path, text) exists is_file files(glob) read_jsonl mtime size absolute`
- System: `run(["git", "status"], dir)` gives `{out, err}`, uses no shell, and fails when the program does. `run_status(...)` gives `{code, out, err}` and does not stop, so use it only to decide by `code`. `env(name) args() stdin() cwd() home() now() exit(code)`
- Network: `fetch(url)` gives the text and fails on an error answer. `fetch(url, {method: "POST", body: {a: 1}, headers: {}})`
- Python: `python("math.sqrt")(16)` calls any importable function that returns text, numbers, lists or maps.

## Guesses

Write `guess VALUE because "REASON"` for anything you have not verified. The mark follows the value through arithmetic, text, calls, branches and loops, and is listed when the value is shown, written to a file or put in a command. `ground run --strict` refuses to write a guess and exits with 3 if one was shown. One limit: when a guessed branch changes a list that has two names, only the name used there is marked.
