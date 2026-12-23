# Ground와 다른 언어 비교

같은 도구를 여러 언어로 쓰고, 결과가 같은지 확인한 뒤 시간과 코드 길이를 쟀습니다. Linux, Python 3.13에서 잰 중앙값(ms)이고, 둘째 실행부터의 시간입니다.

## 이 저장소의 도구 (`python3 run.py`)

`.gnd` 파일 13개 중 도구 4개와 공용 파일 `trail.gnd`(전체 줄의 절반쯤)를 Python으로도 썼습니다. 결과는 넷 다 같습니다.

| | Python | Ground |
|---|---|---|
| `start` | 47.9 | **45.8** |
| `user_lines` | 38.7 | **35.6** |
| `read_coverage` | 209.7 | **175.1** |
| `literal_origin` | **481.6** | 491.5 |
| 코드 길이 (글자) | **7412** | 7542 |

`literal_origin`은 시간의 대부분을 git을 기다리는 데 씁니다. 재는 때마다 2~4% 안에서 Python이 조금 빨랐습니다.

## 오픈소스 플러그인 (`python3 opensource/run.py`)

[superpowers](https://github.com/obra/superpowers)(MIT, Jesse Vincent)의 Bash 도구 4개를 Ground와 Python으로 옮겼습니다. 원본은 `opensource/original`에 라이선스와 함께 그대로 있습니다. 세 언어에 같은 입력을 넣어 원본과 비교했고, 127가지 입력에서 모두 같았습니다.

| | Bash 원본 | Python | Ground |
|---|---|---|---|
| `session-start` 시간 | **8.1** | 21.9 | 24.0 |
| `find-polluter` 시간 | **17.1** | 41.5 | 40.0 |
| `review-package` 시간 | **36.9** | 49.8 | 47.7 |
| `task-brief` 시간 | **28.1** | 36.1 | 34.5 |
| `session-start` 글자 | 2922 | 782 | **732** |
| `find-polluter` 글자 | 1326 | 1106 | **910** |
| `review-package` 글자 | 1604 (일부만 옮김) | 851 | **765** |
| `task-brief` 글자 | 7910 (일부만 옮김) | **3728** | 3904 |

- **시간은 Bash가 가장 빠릅니다.** Bash는 2ms쯤에 시작하고, Python과 Ground는 시작에만 10ms 넘게 걸립니다. 세션마다 한 번 도는 도구라면 느낄 수 없는 차이입니다.
- **Ground와 Python은 사실상 비깁니다.** 차이가 1~3ms이고, `session-start`는 재는 때마다 앞뒤가 바뀌었습니다.
- **길이는 Ground가 셋에서 Python보다 짧습니다.** `task-brief`는 5% 깁니다. 주석, 빈 줄, `example`은 빼고 셌습니다.
- 옮기지 않은 것: `review-package`와 `task-brief`에서 저장할 파일을 적지 않았을 때 폴더를 정하는 부분(`sdd-workspace`), 계획 파일이 지워졌을 때 저장본을 쓰는 부분. 그래서 이 둘의 글자 수는 원본과 바로 비교할 수 없습니다.
- 다른 점: 오류 문장과 종료 코드 번호(원본 2, 3, 4 → Ground 1). Ground에는 오류 출력(stderr)에 직접 쓰는 방법이 없어서 알림을 일반 출력에 씁니다. `session-start`의 JSON은 글자가 아니라 내용이 같은지 봤습니다.
- 이 일을 하다가 Ground가 느린 곳 세 군데를 찾아 고쳤습니다. 고치기 전 `task-brief`는 Python 35.5, Ground 51.5였습니다.
