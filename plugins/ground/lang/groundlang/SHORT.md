Ground is short Python that checks its data and stops by itself when the data is bad.

Kinds: `text int number bool date time "a" | "b" text 'REGEX' [KIND] {*: KIND}` (any keys) `KIND?` (may be none). `number '(\S+) kg'` takes the number out of a text of that form, `{name: text, km: int} '(\S+) ran (\d+) km'` one `( )` for each part. Everything that is read gets a kind, with the limits that the task makes possible: a child's age `0..15`. `by PART` before the `]` only when the task says that no two rows share that part. A regex is no stricter than the task.
Also `line matches '^\w+ idle$'`, `json_parse(text)`, `m[key]`, `if c then a else b`, `require c, "message"`. Longer programs have blocks: `var n = 0`, `for x in xs`, `if x > 2`, `n += x`, `end if`, `end for`, each on a line of its own. `ground guide all` prints the whole language.

What you cannot know is a `guess`; do not search the computer for it.

Task: hours.csv has the header `name,hours`, one row per shift. Print the total, how many shifts were over 8 hours, and the hours of `ana`.
```
let rows = read_csv("hours.csv") as [{name: text, hours: number 0..24}]
show "total: {sum(rows, r -> r.hours)}"
show "long: {count(rows, r -> r.hours > 8)}"
show "ana: {sum(filter(rows, r -> r.name == "ana"), r -> r.hours)}"
```
Task: orders.csv has the header `id,state,price`, no two orders have the same id. Print the dearest order and the state of order 5.
```
let rows = read_csv("orders.csv") as [{id: int, state: "open" | "paid", price: number 0..} by id]
show "dearest: {max_by(rows, r -> r.price).id}"
show "state: {only(filter(rows, r -> r.id == 5)).state}"
```
Task: trip.json has the dates start and end, a budget and what was spent. Print the days and the money left.
```
let t = read_json("trip.json") as {start: date, end: date, budget: number 0.., spent: number 0..} where start <= end and spent <= budget
show "days: {days_between(t.start, t.end)}"
show "left: {t.budget - t.spent}"
```
Task: nap.json has the times from and to of one day. Print the minutes.
```
let n = read_json("nap.json") as {from: time, to: time} where from <= to
show "minutes: {(seconds(n.to) - seconds(n.from)) // 60}"
```
Task: votes.json maps each party to its percent of all votes. Print the strongest party.
```
let votes = read_json("votes.json") as {*: number 0..100} where sum(values(votes)) == 100
show "strongest: {max_by(keys(votes), k -> votes[k])}"
```
Task: mails.txt has one address per line. Print how many different ones there are and how many end in .org.
```
let mails = lines(read("mails.txt")) as [text '.+@.+']
show "different: {len(unique(mails))}"
show "org: {count(mails, m -> m.endswith(".org"))}"
```
Task: `sh temps.sh` prints one temperature per line. Print the average with one decimal.
```
let temps = lines(run(["sh", "temps.sh"]).out) as [number -60..60]
show "average: {round(sum(temps) / len(temps), 1)}"
```
Task: `sh weigh.sh` prints lines such as `tom 4.5 kg`. Print the average weight with one decimal.
```
let kg = lines(run(["sh", "weigh.sh"]).out) as [number 0..20 '\S+ (\S+) kg']
show "average: {round(sum(kg) / len(kg), 1)}"
```
Task: runs.txt has lines such as `ann ran 5 km`. Print who ran farthest.
```
let runs = lines(read("runs.txt")) as [{name: text, km: number 0..200} '(\S+) ran (\S+) km']
show "farthest: {max_by(runs, r -> r.km).name}"
```
Task: Print the price of a tram ticket in Rome.
```
let price = guess 1.5 because "from memory, not checked"
show "price: {price}"
```

The next task is as easy as these. Do not think about it: take the nearest program and change it.
