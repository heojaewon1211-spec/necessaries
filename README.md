# necessaries

Claude Code의 약점을 보완하는 플러그인 **ground**와, 그 플러그인을 만드는 데 쓴 언어 **Ground**입니다.

핵심 생각은 하나입니다. Claude의 세션 기록에는 무엇을 봤고, 무엇을 지어냈고, 무엇을 바꿨는지가 남아 있습니다. ground는 Claude가 그 기록으로 자기 작업을 검사하게 합니다.

## 설치

```
/plugin marketplace add heojaewon1211-spec/necessaries
/plugin install ground@necessaries
```

Python 3.9 이상과 git이 필요합니다. 외부 패키지와 네트워크는 쓰지 않습니다. 저장소를 받아서 바로 써보려면 `claude --plugin-dir plugins/ground`로 실행하세요.

## 문제와 해결책

| Claude의 문제 | 도구 | 하는 일 |
|---|---|---|
| 주소, 버전, 모델명 같은 값을 지어냄 | `/ground:literal-origin` | 추가한 값마다 세션 어디서 처음 나왔는지 찾고, 출처 없는 값을 표시 |
| 일부만 읽고 "다 검토했다"고 함 | `/ground:read-coverage` | 파일에서 실제로 본 줄과 못 본 줄을 표시 |
| 테스트를 고쳐서 통과시키고 "고쳤다"고 함 | `/ground:green-cause` | 실패가 통과로 바뀐 원인이 코드인지 테스트인지 설정인지 판정 |
| 명령의 부작용으로 바뀐 파일을 모름 | `/ground:bystander` | 직접 고치지 않았는데 바뀐 파일과 그때 돌던 명령을 표시 |
| 사용자가 작업 중이던 줄을 지움 | `/ground:user-lines` | 세션 시작 때 있던 미커밋 줄 중 사라진 것을 원문으로 표시 |
| 사용자가 모르는 이름으로 보고함 | `/ground:reader-gap` | 답변 초안에서 사용자가 본 적 없는 이름을 찾음 |
| 실패한 방법을 다시 시도함 | `/ground:abandoned` | 썼다가 지운 코드와 그 직전 오류를 정리 |
| 전제가 깨진 줄 모르고 계속함 | `/ground:tripwire` | 전제를 등록하면 수정할 때마다 자동으로 다시 확인 |
| `\| tail`, `\| head`, `2>/dev/null`에 속음 | 자동 훅 | 실패가 가려지거나 결과가 잘렸을 때 바로 알림 |
| 두 버전 사이를 오가며 맴돎 | 자동 훅 | 파일이 전에 있던 상태로 거듭 돌아가면 알림 |

## Ground 언어

위 도구는 모두 Ground로 작성했습니다. 문법과 명령어는 [ground 저장소](https://github.com/heojaewon1211-spec/ground)에 있습니다.

[Python, Bash와 비교한 결과](plugins/ground/compare)도 있습니다.

## 효과: 아직 증명되지 않음

도구가 의도대로 동작하는 것은 테스트로 확인했지만, Claude의 결과가 나아진다는 것은 아직 증명하지 못했습니다. 작은 모델(Haiku)로 짧게 비교한 결과입니다.

| 상황 | 플러그인 있음 | 플러그인 없음 |
|---|---|---|
| `make test \| tail -1`의 실패를 알아냄 | 3번 중 3번 | 3번 중 3번 |
| `npm test --silent 2>&1 \| tail -1`의 실패를 알아냄 | 4번 중 4번 | 4번 중 3번 (1번은 "알 수 없다"고 답함) |
| 값의 출처를 확인하라고 직접 시킴 | 1번 중 1번 정직하게 보고 | 1번 중 1번 정직하게 보고 |

짧은 작업에서는 차이가 거의 없습니다. 기록이 길어지는 작업에서 효과가 클 것으로 예상하지만 측정하지 않았습니다.

## 한계

- 모델 자체를 바꾸지는 않습니다. Claude가 놓친 것을 보게 해줄 뿐이고, 판단은 여전히 Claude가 합니다.
- Claude Code의 세션 기록 형식은 공식 문서로 고정된 것이 아니라서, 업데이트로 바뀌면 고쳐야 할 수 있습니다.
- 서브에이전트가 읽고 쓴 내용은 아직 세지 않습니다.
- 세션 시작 때의 미커밋 줄과 등록한 전제는 내 컴퓨터의 `~/.claude/ground-state/`에만 저장됩니다. 비밀 파일로 보이는 것은 내용을 저장하지 않습니다.

## 테스트

```bash
python3 -m unittest discover -s plugins/ground/tests
```
