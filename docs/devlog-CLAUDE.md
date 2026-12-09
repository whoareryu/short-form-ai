# devlog

허브: [루트 CLAUDE.md](../CLAUDE.md)

개발 일지 숏츠 생성기. 하루의 커밋과 결과 화면으로 세로 숏폼 한 편을 만든다. 설계는 `docs/design/devlog-shorts.md`.

## 명령
- 만들기: `worker/.venv/bin/python -m devlog.make --date YYYY-MM-DD [--out DIR]`(저장소 루트에서, 기본 오늘·한국 시간). 결과는 `devlog/out/<날짜>/`(git 무시)
- 곡 받기: `devlog/scripts/fetch_music.sh`(sha256 확인)
- 데모 릴스: `worker/.venv/bin/python devlog/scripts/demo_reel.py <원본> <숏폼> <출력> --source-label ... --credit ...`(예시는 `devlog/copy/intro-posts.md`)
- 소개 카드뉴스: `worker/.venv/bin/python devlog/scripts/intro_cards.py "$PWD" devlog/out/intro-cards`(문구는 `devlog/copy/intro-posts.md`)
- 테스트: `worker/.venv/bin/python -m pytest -q devlog/tests`(`scripts/check.sh`가 돌린다)

## 파일
- `sources.py`: 재료(그날 커밋, N일차, 우리 화면 캡처, 출처 목록에 있는 원본의 숏츠 프레임)와 원본 출처 목록 `SOURCE_CREDITS`
- `script.py`: `claude -p` 대본과 응답 검증
- `privacy.py`: 비밀처럼 보이는 문자열 거름, 허용 폴더 검사, 얼굴 흐림(worker `faces` 검출기)
- `frames.py`: 장면 정지 화면, 글자·숫자·기록 카드, 안내 화면
- `video.py`: 장면 잇기·배경음악 FFmpeg 명령
- `music.py`, `music/LICENSES.txt`: 곡 목록과 라이선스(곡 파일은 git 무시)
- `deploy/`: 매일 실행 launchd 예시(등록하지 않음)

## 규칙
- `worker/.venv`를 쓰고 worker의 `render`·`llm`·`plan` 모듈을 import해 재사용한다. worker 파일은 여기서 고치지 않는다.
- 이미지는 `worker/out/screens/`와 `SOURCE_CREDITS`에 있는 원본(사람이 나오지 않는 CC BY 영상)의 `worker/out/**/shorts/`만 쓴다. 남의 영상 속 사람은 넣지 않는다. `.env`는 읽지 않는다.
- 캡션 해시태그는 고정 5개(`make.HASHTAGS`), 쓴 원본은 캡션에 출처를 붙인다.
- 게시·외부 업로드 코드는 아직 만들지 않는다(사용자 결정).
- 배경음악은 CC0 곡만 넣는다. 다른 곡을 넣을 때는 곡 페이지의 라이선스를 직접 확인해 `music/LICENSES.txt`에 적는다.
- 테스트는 가짜 git·가짜 claude 실행기와 실제 FFmpeg로 돈다.
