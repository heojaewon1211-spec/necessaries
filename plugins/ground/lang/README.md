# Ground 언어

Ground(근거)는 **LLM이 쓰는 코드를 위해 만든 Python 기반 언어**입니다. 인터프리터는 Python 표준 라이브러리만 쓰므로 Python 3.9 이상만 있으면 바로 실행됩니다. 파일 확장자는 `.gnd`입니다.

## 왜 필요한가

| LLM이 자주 하는 실수 | Ground의 규칙 |
|---|---|
| 확인 안 한 값을 사실처럼 씀 | `guess`로 쓴 값은 계산을 거쳐도 추측 표시가 남아 출력에 드러남 |
| 테스트 없는 함수를 만듦 | 부작용 없는 함수에 `example`이 없으면 실행되지 않음 |
| 실패를 조용히 넘김 | 없는 키, 파일은 즉시 멈춤. `??`나 `try`로 처리해야 함 |
| 무한 루프 | `while`에는 반드시 `upto 횟수`를 적음 |
| 출력이 잘린 줄 모름 | `show`가 생략한 줄 수를 항상 알림 |
| 블록 끝을 헷갈림 | `end if`, `end 함수이름`처럼 닫는 대상을 적음 |
| 오류를 하나씩 고치며 반복 | 실행 전에 이름, 인자, 부작용 문제를 한 번에 모두 보여주고 고치는 법을 제시 |

## 실행 명령어

```bash
python3 plugins/ground/lang/ground.py run 파일.gnd [인자]     # 검사 후 실행
python3 plugins/ground/lang/ground.py run --strict 파일.gnd   # 결과가 추측에 기대면 종료 코드 3
python3 plugins/ground/lang/ground.py check 파일.gnd          # 실행 없이 검사만
python3 plugins/ground/lang/ground.py test 파일.gnd           # 함수의 example을 모두 실행
python3 plugins/ground/lang/ground.py guide                   # Claude용 한 페이지 문법서
```

## 문법 명령어

| 명령어 | 뜻 | 예 |
|---|---|---|
| `let` | 바꿀 수 없는 값 | `let a = 1` |
| `var` | 바꿀 수 있는 값 | `var n = 0` 다음 `n = n + 1` |
| `fn ... end 이름` | 함수 | `fn add(a, b)` ... `end add` |
| `effect` | 파일, 명령, 출력을 쓰는 함수 표시 | `fn main() effect` |
| `example ... is ...` | 함수 안에 적는 테스트 | `example add(1, 2) is 3` |
| `example ... fails` | 실패해야 하는 예 | `example number("x") fails` |
| `return` | 값 돌려주기 | `return a + b` |
| `if` `elif` `else` `end if` | 조건 | `if n > 0` |
| `if ... then ... else ...` | 조건식 | `let s = if n > 0 then "양수" else "음수"` |
| `for ... in` `end for` | 반복 | `for x in [1, 2]`, `for 키, 값 in 맵` |
| `while ... upto` `end while` | 횟수 제한이 있는 반복 | `while n < 5 upto 100` |
| `break` `continue` | 반복 멈춤, 건너뜀 | |
| `show` | 출력 | `show "합계 {n}"` |
| `show ... upto` | 줄 수를 제한한 출력 | `show rows upto 10` |
| `guess ... because` | 추측한 값 | `guess 8080 because "흔한 기본값"` |
| `settle ... by` | 증거를 확인해 추측 표시 제거 | `settle port by 설정파일내용` |
| `require` | 조건이 틀리면 멈춤 | `require n > 0, "n은 양수여야 함"` |
| `??` | 실패했을 때 대신 쓸 값 | `read("a.txt") ?? ""` |
| `try` | 실패를 값으로 받기 | `let r = try read("a.txt")` 다음 `r.ok` |
| `use` | 다른 `.gnd` 파일 가져오기 | `use "lib.gnd"` |
| `\|>` | 값을 다음 함수로 넘기기 | `xs \|> sort() \|> len()` |
| `matches` | 정규식 비교 | `s matches '^a'` |
| `in` `not in` | 포함 여부 | `"a" in xs` |
| `and` `or` `not` | 논리 | |
| `->` | 짧은 함수 | `map(xs, x -> x * 2)` |

## 내장 함수

**부작용 없음 (어디서나 사용)**

| 분류 | 함수 |
|---|---|
| 글자 | `len` `text` `trim` `lower` `upper` `lines` `split` `join` `replace` `starts` `ends` `repeat` `slice` |
| 패턴 | `find` `find_all` `sub` `escape` `glob_match` |
| 숫자 | `number` `abs` `round` `range` `sum` `min` `max` |
| 목록 | `push` `map` `filter` `any` `all` `sort` `unique` `reverse` |
| 맵 | `keys` `values` `has` |
| 기타 | `kind` `hash` `json_parse` `json_text` `seconds` `basename` `dirname` `path_join` `relative` |

**부작용 있음 (`effect` 함수와 파일 맨 바깥에서만 사용)**

| 분류 | 함수 |
|---|---|
| 파일 | `read` `write` `exists` `is_file` `files` `read_jsonl` `mtime` `size` `absolute` |
| 시스템 | `run` `env` `args` `stdin` `cwd` `home` `now` `exit` |
| Python | `python("math.sqrt")(16)`처럼 Python 함수를 직접 호출 |

## 예제

```
fn price(n, tax)
  example price(100, 0.1) is 110
  return round(n * (1 + tax))
end price

let tax = guess 0.1 because "세율을 확인하지 않음"
show "가격: {price(5000, tax)}원"
```

출력:

```
가격: 5500원  [guess 1]

This output rests on guesses:
  [guess 1] 0.1 at price.gnd:6: 세율을 확인하지 않음
```

## 한계

- 인터프리터 방식이라 무거운 계산에는 느립니다. 그런 부분은 `python(...)`으로 부르세요.
- 추측 값으로 갈라진 `if` 이후의 코드는, 선택된 블록이 건드리지 않은 값이면 표시가 붙지 않습니다.
- `write`로 저장한 파일에는 추측 표시가 남지 않습니다.
