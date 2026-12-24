Ground is short Python that checks its data. Whole programs:

```
let rows = read_csv("hours.csv") as [{name: text, hours: number 0..80} by name]
show "total: {sum(rows, r -> r.hours)}, long: {count(rows, r -> r.hours > 8)}, most: {max_by(rows, r -> r.hours).name}"
```
```
let trip = read_json("trip.json") as {start: date, end: date, budget: number 0.., spent: number 0..} where start <= end and spent <= budget
show "days: {days_between(trip.start, trip.end)}, left: {trip.budget - trip.spent}"
```
```
let shares = read_json("shares.json") as {*: number 0..100} where sum(values(shares)) == 100
show "biggest: {max_by(keys(shares), k -> shares[k])}"
```
```
let mails = lines(read("mails.txt")) as [text '\S+@\S+']
show "different: {len(unique(mails))}"
```
```
let kg = [match(l, '^(\S+) kg$').groups[0] as number 0..500 for l in lines(read("weights.txt"))]
show "average: {round(sum(kg) / len(kg), 1)}"
```
```
let jobs = [match(l, '^(\S+) (ok|failed)$').groups for l in lines(run(["sh", "jobs.sh"]).out)]
show "failed: {count(jobs, j -> j[1] == "failed")}"
```

`as` converts and checks: the program stops by itself on bad data. Numbers get limits that fit the task (a child's age `0..15`, a price `0.01..`), `by` says that there is one row per something, `where` what must hold between parts or for the whole.
Kinds: `text int number bool date time "a" | "b" text 'REGEX' [KIND] {*: number 0..}` (any keys) `text?` (may be none).
Also `require c, "message"`, `only(xs)` (the one item), `line matches '^\w+ idle$'`, `(seconds("10:30") - seconds("09:00")) // 60`, `json_parse(text)`, `m[key]`, `var n = 0`, `if c ... else ... end if`, `for x in xs ... end for`.
A value you do not know: `show guess 80 because "usual, not checked"`. For anything longer than a few lines, `ground guide all` prints the whole language.

Answer with the program at once: no planning, no comments, no edge cases beyond the kinds. It takes one to four lines.
