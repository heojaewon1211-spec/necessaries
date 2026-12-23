# Ground in one page

Ground is Python, except for what this page says. A word you know from Python means the same here, or does not exist and the error names the right one.

`ground test FILE` (finds every problem, runs the examples), `ground run FILE [ARGS]`, `ground check --json FILE`, `ground -c 'show 1 + 1'`. All problems are listed at once, each with a `fix:` line. Exit codes: 0 fine, 1 failed while running, 2 problems found and nothing ran.

```
let LIMIT = 3                            # cannot change
var total = 0                            # can change
total += 1

fn area(w: number, h: number = 1) -> number   # kinds and defaults are optional
  example area(2, 3) is 6                # a function without `effect` needs at least one example
  example area(2) is 2
  return w * h
end area                                 # `end` repeats what it closes

fn first_number(s)
  example first_number("a 42") is 42
  example first_number("none") fails     # an expected failure
  return number(match(s, '\d+').text)
end first_number

fn main() effect                         # effect: may use files, commands, show
  show area(h: 2, w: 5)                  # named arguments
  let port = guess 8080 because "common default, not confirmed"
  show "http://localhost:{port}"         # prints with [guess 1] and explains it at the end
  let conf = read("app.conf") ?? ""      # ?? gives a default when something fails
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
end main

main()
```

## What differs from Python

- `show x` prints. A list prints one item per line. There is no `print`.
- Conditions must be true or false: `len(xs) > 0`, `s != ""`, `x != none`.
- Different kinds cannot be compared or added: `number(s) == 1`, `"{a}{b}"`.
- A missing key, file or match **fails** and stops the program unless `??` or `try` handles it. `try x` gives `{ok, value, reason}`. Using the wrong kind is a bug, not a failure, and cannot be handled.
- `"..."` fills in `{expr}` (`"{}"` and `"{"` alone are plain text) and knows `\n \t \" \\ \{ \}`. `'...'` is raw: use it for regular expressions.
- `+ - * / // %`, `+= -= *= /=`, `and or not`, `in`, `not in`. No `**`, no chained comparisons.
- `if c then a else b` is the expression form. Put it in parentheses inside a larger expression.
- `x -> x + 1` and `(a, b) -> a + b` are short functions. They hold one expression.
- `require condition, "message"` stops with a message.
- `use "lib.gnd"` at the top brings in the functions and `let` values of a file next to this one.
- A name is defined once per function: change a `var` with `=`. A variable may share its name with a built-in: `let lines = lines(s)` works, and `lines(x)` still calls the built-in. `fn` only at the top level, and a value is given back only by `return`.
- `xs[0]`, `xs[-1]`, `xs[1:3]`, `m.key`, `m["key"]`, `m.key = 1`. Lists and maps are shared when assigned, not copied.
- Kinds: `text number bool list map function any`, `[text]` for a list of texts, `text?` for text or none.

## Built-in functions

The value worked on always comes first, so `f(x, a)` and `x.f(a)` are the same.

Pure
- Text: `len text trim lower upper lines split(s, sep) join(list, sep) replace(s, old, new) starts(s, x) ends(s, x) repeat(s, n) slice`, `find(s, part)` gives the position or -1. `split(s)` splits on spaces, `split(s, "")` into characters.
- Regular expressions: `s matches 're'` is true or false, `match(s, 're')` gives `{text, groups, at}` or fails, `match_all(s, 're')` gives a list of those, `match_replace(s, 're', new)`, `escape(s)`. Also `glob_match(path, pattern)`.
- Numbers: `number(text)` or fails, `abs round(n, digits) range(to) range(from, to)`, `min max` of a list or of several values
- Lists: `push(list, x)` changes the list. The rest return new ones: `map filter any all sort(list, x -> key) unique reverse sum`
- Maps: `keys values has(map, key)`
- Other: `kind(x) hash(text) json_parse(text) json_text(x) seconds(iso_time) basename dirname path_join(a, b) relative(path, base)`

Effect. Writing files, running programs and calling Python (except `math`) need permission from the command line: `ground run --allow-write=out --allow-run=git --allow-python=statistics FILE`. `ground needs FILE` lists what a program would use and the options for it. Do not add a permission the user has not agreed to. A refusal is not a failure: `??` and `try` do not catch it.
- Files: `read(path) write(path, text) exists is_file files(glob) read_jsonl mtime size absolute`
- System: `run(["git", "status"], dir)` gives `{code, out, err}` and uses no shell. `env(name) args() stdin() cwd() home() now() exit(code)`
- Python: `python("math.sqrt")(16)` calls any importable function that returns text, numbers, lists or maps.

## Guesses

Write `guess VALUE because "REASON"` for anything you have not verified. The mark follows the value through arithmetic, text, calls, branches and loops, and is listed when the value is shown, written to a file or put in a command. `ground run --strict` refuses to write a guess and exits with 3 if one was shown. One limit: when a guessed branch changes a list that has two names, only the name used there is marked.
