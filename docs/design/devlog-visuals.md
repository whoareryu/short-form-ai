# 개발 일지 그림: 기능 설명 그림과 화면 자동 캡처

허브: [루트 CLAUDE.md](../../CLAUDE.md)

개발 일지 숏츠(`docs/design/devlog-shorts.md`)가 "무엇이 바뀌었나"를 글자 카드가 아니라 그림으로 보여 주게 한다. 사용자 요청(2026-12-14): 일반인이 보고 넘기지 않도록, 그날 추가한 기능을 이미지로 전달한다. 결정: 실제 화면 + 설명 그림.

## 1. 기능 설명 그림 (`card:explain`)
- 대본(`devlog/script.py`)의 장면이 `image: "card:explain"`과 `explain {kind, title, items}`를 고를 수 있다.
  - `before_after`: 항목 2개(전·후)
  - `steps`: 항목 2~4개, 화살표로 잇는다
  - `points`: 항목 2~3개
- 제목 16자, 항목 18자 이내. 설명 그림은 여러 장면에서 반복해도 된다(다른 그림은 장면마다 한 번).
- 글자는 비밀 거름(`privacy.redact`)을 거친다. 그리기는 `frames.explain_card`.

## 2. 화면 자동 캡처 (`devlog/screens.py`)
목표: 화면 코드가 바뀐 날, 실제 우리 화면을 휴대폰 크기로 찍어 그날 재료에 넣는다.

흐름(`daily.run`이 만들기 전에 부른다. 19:00 게시와 23:55 모두):
1. 그날(한국 시간) `frontend/`를 바꾼 커밋이 없으면 건너뛴다.
2. `NEXT_PUBLIC_API_BASE=http://api.capture.test`로 `next build` 후 `next start`(127.0.0.1:3917). `node_modules`가 없으면 `npm ci`.
3. `devlog/capture/shoot.py`(별도 venv, Playwright 크로미움)가 8개 화면을 찍는다: upload, photo, login, processing, protagonist, transcript, result, failed. 390×844, 2배(780×1688 PNG).
4. 찍은 그림 중 처음이거나 달라진 것만 `worker/out/screens/auto/`에 옮긴다. 재료 고르기(`sources.captures`)는 그날 바뀐 이미지만 쓰므로 달라진 화면만 그날 일지에 들어간다.

데이터:
- API는 모두 가로채 가짜 응답으로 답한다(`shoot.answer`). 실제 백엔드·DB·R2에 닿지 않고 로그인도 하지 않는다.
- 영상·인물 사진은 사람 없이 만든 예시 그림(그라데이션 + "예시 원본 영상", "인물 1")이다(`screens.media`). 남의 영상은 쓰지 않아 출처가 필요 없다.
- 화면 시계는 2026-12-14 19:00(한국 시간)으로 고정하고 애니메이션을 끈다. 같은 화면을 두 번 찍으면 0픽셀 차이였다. 바뀐 픽셀 0.005% 미만은 같은 화면으로 본다.

실패: 캡처가 실패하면 경고만 남기고 일지는 기존 재료로 만든다. 캡처 venv가 없으면 건너뛴다.

설치(PC마다 한 번):
- `uv venv -p 3.12 devlog/capture/.venv && uv pip install -p devlog/capture/.venv/bin/python -r devlog/capture/requirements.txt`
- `devlog/capture/.venv/bin/playwright install chromium`
- `sudo devlog/capture/.venv/bin/playwright install-deps chromium`(시스템 라이브러리)

## 3. 안 할 것
- 실제 운영 데이터나 사용자 화면을 찍지 않는다.
- 화면을 바꾸지 않은 날에 같은 화면을 다시 올리지 않는다.
- 화면별로 강조 표시(화살표, 확대)를 넣는 일은 이번에 하지 않는다.

## 4. 확인 기준
- `devlog/tests/test_screens.py`: 바뀐 그림만 옮기기, 그날 `frontend/` 커밋 판정, 건너뛰기, 예시 미디어.
- `devlog/tests/test_daily.py`: 만들기 전에 캡처하고, 캡처가 실패해도 만든다. 게시한 날은 찍지 않는다.
- 실제 실행(2026-12-14, 개발 폴더): `python -m devlog.screens --force` 18초, 8장 저장, 두 번째 실행은 옮긴 파일 0장, 서버 프로세스 남지 않음.
