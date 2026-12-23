"""ground learn: nine small exercises for someone who has never programmed. (title, what to know, task, expected output)"""

KO = {
    "hello": "Ground 연습을 시작합니다. 코드를 직접 입력하고 Enter를 누르세요.\n`답`은 정답 보기, `다음`은 건너뛰기, `끝`은 그만하기입니다.",
    "right": "맞았습니다!", "wrong": "아직 아닙니다. 나온 결과:", "nothing": "(출력 없음)", "wanted": "나와야 하는 결과:",
    "done": "끝! 이제 `ground repl`에서 마음대로 써보거나, 메모장에 코드를 적어 hello.gnd로 저장한 뒤 `ground hello.gnd`로 실행하세요.",
    "answer": ("답", "answer"), "next": ("다음", "next"), "quit": ("끝", "quit"),
}
EN = {
    "hello": "Let's learn Ground. Type the code yourself and press Enter.\n`answer` shows a solution, `next` skips, `quit` stops.",
    "right": "Right!", "wrong": "Not yet. You got:", "nothing": "(no output)", "wanted": "It should be:",
    "done": "Done! Play in `ground repl`, or save code in a file such as hello.gnd and run it with `ground hello.gnd`.",
    "answer": ("answer",), "next": ("next",), "quit": ("quit",),
}
LESSONS = [
    (("글자 보여주기", '`show`는 화면에 보여줍니다. 글자는 큰따옴표로 감쌉니다.\n  예: show "안녕"', "hello 라는 글자를 보여주세요."),
     ("Showing text", '`show` puts something on the screen. Text goes in double quotes.\n  Example: show "good morning"', "Show the text hello."),
     'show "hello"', "hello"),
    (("계산하기", "`+` 더하기, `-` 빼기, `*` 곱하기, `/` 나누기입니다. 숫자에는 따옴표를 쓰지 않습니다.\n  예: show 2 + 3", "12 곱하기 5를 계산해서 보여주세요."),
     ("Calculating", "`+ - * /` calculate. Numbers have no quotes.\n  Example: show 2 + 3", "Show 12 times 5."),
     "show 12 * 5", "60"),
    (("값에 이름 붙이기", '`let`은 값에 이름을 붙입니다. 글자 안에서 `{ }`에 이름을 넣으면 값이 들어갑니다.\n  예: let age = 20\n      show "나이: {age}"', 'price 라는 이름을 1000 에 붙이고, "price: 1000" 이 나오게 하세요. (두 줄)'),
     ("Naming a value", '`let` names a value. Inside text, `{ }` puts the value in.\n  Example: let age = 20\n           show "age: {age}"', 'Name 1000 `price`, then make it show "price: 1000". (two lines)'),
     'let price = 1000\nshow "price: {price}"', "price: 1000"),
    (("목록", "`[ ]` 안에 여러 값을 담습니다. `sum`은 합계, `len`은 개수, `max`는 가장 큰 값입니다.\n  예: show len([5, 8])", "3, 4, 5 의 합계를 보여주세요."),
     ("Lists", "`[ ]` holds several values. `sum` adds them, `len` counts them, `max` is the largest.\n  Example: show len([5, 8])", "Show the sum of 3, 4 and 5."),
     "show sum([3, 4, 5])", "12"),
    (("반복하기", "`for`는 목록의 값을 하나씩 꺼내 같은 일을 합니다. `end for`로 끝냅니다.\n  예: for x in [1, 2]\n        show x + 1\n      end for", "1, 2, 3 을 각각 10 배 해서 한 줄에 하나씩 보여주세요."),
     ("Repeating", "`for` takes the values of a list one by one. `end for` closes it.\n  Example: for x in [1, 2]\n             show x + 1\n           end for", "Show 1, 2 and 3 times 10, one per line."),
     "for x in [1, 2, 3]\n  show x * 10\nend for", "10\n20\n30"),
    (("조건", '`if`는 맞을 때만 실행합니다. 아니면 `else` 쪽을 실행하고, `end if`로 끝냅니다.\n  예: if 3 > 5\n        show "big"\n      else\n        show "small"\n      end if', '7 이 5 보다 크면 "yes", 아니면 "no" 를 보여주세요.'),
     ("Deciding", '`if` runs its lines only when the condition holds, otherwise the `else` lines. `end if` closes it.\n  Example: if 3 > 5\n             show "big"\n           else\n             show "small"\n           end if', 'Show "yes" if 7 is greater than 5, otherwise "no".'),
     'if 7 > 5\n  show "yes"\nelse\n  show "no"\nend if', "yes"),
    (("함수 만들기", "`fn`은 일을 묶어 이름을 붙입니다. `example`에는 맞는 결과를 하나 적어야 하고, Ground가 확인에 씁니다.\n  예: fn double(n)\n        example double(2) is 4\n        return n * 2\n      end double\n      show double(10)", "n 에 1 을 더하는 plus 함수를 만들고, plus(9) 를 보여주세요."),
     ("Making a function", "`fn` gives a piece of work a name. `example` states one right result, used to test it.\n  Example: fn double(n)\n             example double(2) is 4\n             return n * 2\n           end double\n           show double(10)", "Make a function plus that adds 1 to n, and show plus(9)."),
     "fn plus(n)\n  example plus(1) is 2\n  return n + 1\nend plus\nshow plus(9)", "10"),
    (("이상한 값 막기", '`as`는 글자를 숫자로 바꾸면서, 말이 되는 범위인지 확인합니다. 벗어나면 멈춥니다.\n  예: show "20" as number 0..150', '글자 "90" 을 0부터 100까지의 숫자로 바꾸고, 거기에 5 를 더해 보여주세요. (`as` 부분은 괄호로 묶기)'),
     ("Refusing odd values", '`as` turns text into a number and checks that it makes sense. Outside the limits the program stops.\n  Example: show "20" as number 0..150', 'Turn the text "90" into a number from 0 to 100, add 5 and show it. (put the `as` part in parentheses)'),
     'show ("90" as number 0..100) + 5', "95"),
    (("추측 표시하기", 'Ground만의 기능입니다. 확실하지 않은 값은 `guess`로 적고 이유를 씁니다. 그 값을 쓴 결과에는 표시가 붙습니다.\n  예: let people = guess 30 because "아직 안 세어봄"\n      show people', 'rate 를 "확인 안 함" 이라는 이유로 추측 5 로 정하고, rate * 2 를 보여주세요.'),
     ("Marking a guess", 'Only Ground has this. Write a value you are not sure of with `guess` and a reason. Results that use it are marked.\n  Example: let people = guess 30 because "not counted yet"\n           show people', 'Make rate a guess of 5 because "not checked", and show rate * 2.'),
     'let rate = guess 5 because "?"\nshow rate * 2', "10  [guess 1]"),
]
