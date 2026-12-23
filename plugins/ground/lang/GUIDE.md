# Ground in one page

Commands: `ground.py run [--strict] FILE [ARGS]`, `check FILE`, `test FILE`, `guide`. Exit codes: 0 fine, 1 failed while running, 2 static problems (nothing ran), 3 output rests on a guess (`--strict` only).

```
use "lib.gnd"                          # functions and `let` constants of a file next to this one

let LIMIT = 3                          # cannot change
var total = 0                          # can change: total = total + 1

fn area(w, h)                          # pure: must have at least one example
  example area(2, 3) is 6
  example area("x", 3) fails           # an expected failure, not a type error
  return number(w) * number(h)
end area                               # `end` repeats the name of what it closes

fn main() effect                       # effect: may read, write, run, show
  let port = guess 8080 because "common default, not confirmed"
  show "http://localhost:{port}"       # prints with [guess 1], and lists the guess at the end
  let conf = read("app.conf") ?? ""    # ?? handles an expected failure
  if conf matches 'port=8080'
    let sure = settle port by conf     # removes the mark; needs non-empty evidence
    show sure
  elif conf == ""
    show "no config"
  else
    show "different port"
  end if
  for i, row in lines(conf)            # list: item | index, item.  map: key, value
    show "{i}: {trim(row)}"
  end for
  var n = 0
  while n < LIMIT upto 100             # every while states its limit
    n = n + 1
  end while
  show range(1000) upto 5              # says how many lines were left out (default limit 200)
end main

main()
```

## Rules that differ from Python

- Conditions must be `true` or `false`. Write `len(xs) > 0`, not `xs`.
- Comparing different kinds (`"1" == 1`) is an error. `none` may be compared with anything.
- `+` joins text with text only. Use `"{a}{b}"`.
- A missing key, file or match is a **failure**: it stops the program unless `??` or `try` handles it. Type errors are bugs and are never swallowed.
- `try x` gives `{ok, value, reason}`.
- No shadowing, no nested `fn`. Lambdas: `x -> x + 1`, `(a, b) -> a + b`. A lambda captures values, not variables.
- Lists and maps are shared, not copied, when assigned or passed.
- Slices: `slice(x, from, to)`. Negative indexes work: `xs[-1]`.
- `x |> f(a)` is `f(x, a)`.
- `"..."` interpolates `{expr}` and has escapes (`\n \t \" \\ \{ \}`). `'...'` is raw, for regular expressions.
- `if c then a else b` is the expression form. In a larger expression put it in parentheses.

## Guesses

Arithmetic, text, function calls and branches all pass the mark on. Two limits: code after an `if` on a guess is not marked when nothing in the taken branch touched it, and files written with `write` hold plain values.

## Built-in functions

Pure
- Text: `len text trim lower upper lines split(s, sep) join(list, sep) replace(s, old, new) starts ends repeat slice`
- Patterns: `s matches 're'`, `find('re', s)` gives `{text, groups, at}` or fails, `find_all('re', s)`, `sub('re', new, s)`, `escape`, `glob_match(path, pattern)`
- Numbers: `number(text)` (fails if it is not one), `abs round(n, digits) range(to) range(from, to)`
- Lists: `push(list, x)` (changes the list), `map filter any all sort(list, key) unique reverse sum min max len slice`
- Maps: `keys values has(map, key)`, `m.key`, `m["key"]`, `m.key = 1`
- Other: `kind(x) hash(text) json_parse json_text seconds(iso_time) basename dirname path_join relative(path, base)`

Effect
- Files: `read write exists is_file files(glob) read_jsonl mtime size absolute`
- System: `run(["git", "status"], dir)` gives `{code, out, err}` and uses no shell, `env args stdin cwd home now exit(code)`
- Python: `python("math.sqrt")(16)` calls any importable Python function that returns text, numbers, lists or maps. Exceptions become failures.
