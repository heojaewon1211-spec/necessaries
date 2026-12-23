# Ground 언어 (플러그인에 들어 있는 사본)

`groundlang/`은 Ground 0.3의 사본입니다. 플러그인만 설치해도 도구가 돌아가도록 함께 넣었습니다.

문법, 명령어, 내장 함수 설명은 [ground 저장소](https://github.com/heojaewon1211-spec/ground)에 있습니다. 언어를 고칠 때는 그 저장소를 고친 뒤 `groundlang` 폴더를 여기로 복사하세요.

```bash
python3 plugins/ground/lang/ground.py run 파일.gnd     # 검사 후 실행
python3 plugins/ground/lang/ground.py test 파일.gnd    # 함수의 example을 모두 실행
python3 plugins/ground/lang/ground.py guide            # Claude용 한 페이지 문법서
```
