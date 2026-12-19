# devlog

허브: [루트 CLAUDE.md](../CLAUDE.md)

개발 일지 숏츠 생성기. 하루의 커밋과 결과 화면으로 세로 숏폼 한 편을 만든다. 설계는 `docs/design/devlog-shorts.md`.

## 명령
- 만들기: `worker/.venv/bin/python -m devlog.make --date YYYY-MM-DD [--out DIR]`(저장소 루트에서, 기본 오늘·한국 시간). 결과는 `devlog/out/<날짜>/`(git 무시)
- 효과음·목소리 받기: `worker/scripts/fetch_sfx.sh`, `worker/scripts/fetch_qwen_tts.sh`(기본 엔진 Qwen, 전용 venv와 모델), `worker/scripts/fetch_tts.sh`(예전 엔진 Supertonic)(sha256 확인, 파일은 git 무시). 운영은 `scripts/deploy.sh`가 파일이 없을 때 부르고, 못 받으면 경고만 남긴다(효과음이 없으면 빼고 만든다)
- 데모 릴스: `worker/.venv/bin/python devlog/scripts/demo_reel.py <원본> <숏폼> <출력> --source-label ... --credit ...`(예시는 `devlog/copy/intro-posts.md`). 전후 비교는 `--segments <구간 json> --title ...`(beforeafter가 부른다)
- 소개 카드뉴스: `worker/.venv/bin/python devlog/scripts/intro_cards.py "$PWD" devlog/out/intro-cards`(문구는 `devlog/copy/intro-posts.md`)
- 게시: 19:00 그날 개발 일지 만들기+게시 `worker/.venv/bin/python -m devlog.post`, 12:00 전후 비교 `-m devlog.post --kind beforeafter`(`[--date YYYY-MM-DD]`). 23:55 `-m devlog.daily`는 인사이트 모으기와 만들기만(운영 WSL PC의 systemd `deploy/cutpick-devlog-{post,beforeafter,daily}.timer`, 로그는 `journalctl -u <단위>`)
- 가상 상품 홍보 릴스: `worker/.venv/bin/python -m devlog.promoreel [--count N]`(12:00 대기열에 넣는다, 23:55 `devlog.daily`가 대기열이 2개 미만이면 한 편). 사진은 별도 venv `devlog/imagegen/`(설치는 `devlog/imagegen/requirements.txt`)이고, 도는 동안 작업자와 같은 GPU 잠금 `/tmp/cutpick-gpu.lock`(`CUTPICK_GPU_LOCK`)을 `runner.gpu_lock.gpu_lock_wait`로 잡는다(`promoreel.gpu_lock`·`GpuBusy`로 다시 내보낸다). 30분 안에 못 잡으면 그날은 건너뛴다. 설계 `docs/design/devlog-promo-reels.md`
- 소개 화면 인트로 영상: `devlog/capture/.venv/bin/python devlog/capture/intro/render.py frontend/public/landing`(코드로 그린 7초 `intro.{webm,mp4,jpg}`, 원본 `intro/intro.html`)
- 화면 자동 캡처: `worker/.venv/bin/python -m devlog.screens [--date YYYY-MM-DD] [--force]`(그날 `frontend/` 커밋이 있을 때만, `--force`는 늘). `daily.run`이 만들기 전에 부른다. 찍기는 별도 venv `devlog/capture/`(Playwright). 설계 `docs/design/devlog-visuals.md`
- 중복 릴스 내리기: `worker/.venv/bin/python -m devlog.unpublish`(기본 `--list`, 중복 후보 제안만), `--delete MEDIA_ID ... --yes`(없으면 무엇을 지울지만 출력, 지운 뒤 `posts.json`·`published.json`에 `removed_at`). 토큰에 `instagram_manage_contents` 권한이 필요하다
- 인사이트 보고: `worker/.venv/bin/python -m devlog.insights_report [--date YYYY-MM-DD] [--weekly] [--dry-run] [--offline] [--base DIR]`(09:00 `deploy/cutpick-devlog-report.timer`, 최근 14일 게시물 스냅숏 `out/insights/`, 보고서 `out/reports/`, 슬랙은 `devlog/.env`의 `SLACK_REPORT_WEBHOOK`, 월요일은 주간 보고도, 주간에는 기획 연결 게시물의 태그별 표·다음 기획 제안과 `weekly-<주>.json`). 설계 `docs/design/devlog-insights-report.md`
- 성과 연결 판정(로드맵 3B): `worker/.venv/bin/python -m harness.checks.loop_check [--base devlog/out] [--plans studio/library/plans] [--date YYYY-MM-DD] [--json OUT]`(`insights_coverage`, `loop_report`, `suggestion_hit`, 분모 규칙은 설계 8.3)
- 커머스 변형 대기열 넣기(로드맵 3A): `worker/.venv/bin/python -m devlog.variantqueue [배치 폴더] [--dry-run] [--no-scope] [--no-lock] [--timeout 초]`(기본 `studio/data/variants/`에서 `batch.json`이 있는 가장 늦은 배치). 편마다 `harness.checks.prepost_check`를 하위 프로세스로 `systemd-run --user --scope -p MemoryMax=17G -p MemorySwapMax=0` 안에서, GPU 잠금을 잡고 돌려 통과한 편만 `var-<행 id>`(short_id는 배치)로 12:00 대기열에 넣는다. 운영에서는 `studio/deploy/cutpick-studio-variants.service`가 밤 배치 뒤 `--no-scope`로 부른다(메모리 한도는 단위가 건다). 설계 `docs/design/commerce-3a-posting.md`
- 설명 릴스·카드뉴스(사람이 직접 올린다, 게시 안 함): `worker/.venv/bin/python -m devlog.explainer.make devlog/explainer/topics/reel-<주제>.yaml --out DIR [--preview] [--no-codex]`, 카드 `-m devlog.explainer.cards devlog/explainer/topics/cards-<주제>.yaml --out DIR [--no-motion] [--reels 릴스 결과 부모 폴더] [--no-judge] [--no-codex]`(4:5 1080×1350, 사용자 결정 2026-12-18. 글이 제목 2줄·본문 4줄을 넘으면 멈춘다. 만든 릴스의 `meta.json` 시간표를 그대로 쓴다. 화면 캡처는 글줄 사이 빈 줄(`compose.GAP`)에서만 자르고 못 찾으면 가장자리를 페이드, 도식은 자른 끝 `cards.EDGE_MARGIN` 안에 이름표가 걸리면 실패, 판정 `judge.json`: 자른 가장자리 `edges`, 마스코트 겹침 `mascot`, 장마다 OCR 대조, codex, 실패면 종료 코드 1). 주제 YAML만 바꾸면 같은 길(문장 검사 → 릴스 목소리(`tts.voice` 엔진, 기본 Qwen3-TTS Sohee. 문장과 주제의 `voice_seed`로 시드를 고정해 실행마다 같은 테이크, 합성은 GPU 잠금 안에서) → 시간표(20초 넘으면 안 만듦) → 블렌더 클레이 도식(`blender_scene.py`, Cycles CUDA, 캐시 `~/.cache/cutpick-explainer`)·화면 캡처 → 합성 → 판정 `judge.json`: 형식·−14 LUFS, `harness.checks.explainer_check`, 마스코트 겹침, OCR, codex). 블렌더는 `CUTPICK_BLENDER` 또는 `~/opt/blender/blender`, 글꼴은 `CUTPICK_FONT_DIR`(기본 `~/opt/fonts`의 Pretendard, 없으면 ExtraBold). 마스코트 시안 `-m devlog.explainer.mascot --out DIR`(블렌더 `mascot_scene.py`, 시안 A·B·C 정면·3/4 1080×1350. 캐릭터는 A 싹둑이로 정했고 색은 로고 노랑 몸·은색 날·미색 발(사용자 결정 2026-12-18). 릴스·카드의 모든 장면·장 구석에 같은 싹둑이 정면을 얹는다: 투명 배경 PNG를 한 번 그려 `~/.cache/cutpick-explainer/mascot/`에 두고(`mascot.sprite`), 릴스는 왼쪽 아래(자막 아래, 근거 줄 왼쪽, 폭 140) 숨쉬듯 6화소 위아래, 카드는 위 시연 영역 오른쪽 아래(폭 150, mp4 장도 같이 움직임). 그림이 카드 구석을 덮으면 그림을 낮게 또는 좁게 줄인다(`cards.choose_fit`). 얹기 전 프레임의 마스코트 상자(움직임·여백 포함) 안에 바탕과 다른 글·요소 화소가 한 프레임이라도 있으면 판정 `mascot`이 실패한다). 공개 화면 캡처 `-m devlog.explainer.captures`(`devlog/out/explainer/captures/`). 형식 기준은 `docs/design/reels-reference.md`. 끝 행동 유도는 댓글 키워드(주제의 `keyword`, 한 단어) → DM 자료와 프로필 링크를 함께 쓰고(사용자 결정 2026-12-18), DM으로 보낼 문안(`dm`, 사실만·`https://cutpick.co.kr` 포함·300자 안팎)은 결과 폴더 `dm.txt`에 쓴다(자동 응답은 따로)
- 매일 설명 릴스(게시 안 함): `worker/.venv/bin/python -m devlog.explainer.daily [--date YYYY-MM-DD] [--out-root DIR] [--state FILE] [--dry-run] [--no-codex] [--no-notify]`(06:00 사용자 타이머 `harness/deploy/cutpick-explainer-daily.timer`, 감싸개 `harness/tools/explainer_daily.sh`, `--dry-run`은 claude·캡처·렌더를 부르지 않는다). 지난 성공 실행 뒤(없으면 24시간) main에 머지된 서비스 feat(devlog·studio·harness·loop·docs 범위 제외)가 있으면 `claude -p`로 주제 YAML을 받고(커밋 diff와 서비스 사실 파일을 근거로 넣는다), 형식 검사(`topic.problems`·숫자 훅·title/screen 장면·쓸 수 있는 화면) → 사전 검사(`precheck`: 자막과 칩 겹침, 거의 빈 화면 캡처) → 사실 대조(별도 `claude -p`가 주장마다 근거를 JSON으로 판정, 숫자·조건은 엄격히, `facts.json`)를 통과해야 쓴다. 실패하면 이유를 붙여 2번 더, 그래도 안 되면 `topics/evergreen/`(사람이 사실을 확인한 주제)에서 안 쓴 주제를 쓴다. judge가 모두 통과해야 `<out-root>/<날짜>/`(기본 `/mnt/c/Users/user/Downloads/cutpick-samples/daily`, 결과 폴더는 덮지 않음), 아니면 `<날짜>-failed/reason.txt`. 상태 `~/.local/state/cutpick-explainer-daily.json`(쓴 주제·본 커밋·지난 성공 시각, 파일 잠금)에 영구 실패는 내용 문제만 남기고 GPU 잠금·캡처·claude·codex 실행 오류는 그날만 실패로 둔다. 끝나면 `~/.claude/channels/slack/slackdm.py send`로 알린다(없으면 경고만). 공개 화면 캡처는 첫 화면 인트로를 본 것으로 표시하고 찍는다
- 카드뉴스(캐러셀) 게시: `worker/.venv/bin/python -m devlog.carousel <폴더> <세트 번호> [--dry-run]`(`cards/<세트>/slide-NN.{png,mp4}`에서 같은 번호는 mp4를 동영상 장으로, 아니면 png를 JPEG(품질 95)로 바꿔 이미지 장으로, 2~10장. 캡션은 `captions/cards-<세트>.txt`의 `[게시 캡션]`부터 `[댓글 키워드와 DM 문안]` 앞까지, `publish.check_caption` 적용. 게시 표시는 `cards/<세트>/published.json`. `--dry-run`은 장과 캡션만 보인다)
- 게시 전 교차검증: `devlog.post`가 올리기 직전 `codexgate.review`로 부른다(codex는 `CUTPICK_CODEX` 또는 VS Code 서버 확장 안 가장 새 판, 기록 `out/codex.jsonl`). 설계 `docs/design/devlog-shorts.md` 10절
- 테스트: `worker/.venv/bin/python -m pytest -q devlog/tests`(`scripts/check.sh`가 돌린다. 효과음은 `tests/conftest.py`가 가짜를 끼운다)

## 파일
- `sources.py`: 재료(그날 커밋, N일차, 우리 화면 캡처, 출처 목록에 있는 원본의 숏츠 프레임)와 원본 출처 목록 `SOURCE_CREDITS`와 워터마크 확인 기록 `WATERMARK`(없으면 쓰지 않는다)
- `script.py`: `claude -p` 대본과 응답 검증(문장 규칙·기계 검사는 `studio/wording.py`)
- `privacy.py`: 비밀처럼 보이는 문자열 거름, 허용 폴더 검사, 얼굴 흐림(worker `faces` 검출기)
- `frames.py`: 장면 정지 화면, 글자·숫자·기록 카드, 안내 화면
- `make.py`, `video.py`: 장면 잇기·음성 FFmpeg 명령, 음성 길이에 장면 맞추기, 효과음(worker `render.sfx`)
- `codexgate.py`: 게시 전 codex 교차검증(접촉 시트·글·소리 측정 → 판정 JSON, 근거 없는 글자 지적은 한 번 다시 받고 빼기, 고칠 수 있으면 다시 만들기, 최대 3번, 안 되면 올리지 않음)
- `ocrcheck.py`: 화면 글자 OCR 대조(장면마다 프레임 → RapidOCR 한국어 → 자막 단위 일치 점수, 0.8 미만이면 실패, 웹 오류 문구가 읽히면 실패). 배포 때 `python -m devlog.ocrcheck`로 모델을 미리 받는다
- `beforeafter.py`: 전후 비교 릴스(영상 자체를 즐기게: CutPick이 고른 장면에서 시간 순 4~6개를 4~7초로 넓혀 크로스페이드로 잇고, 첫 한 줄 `TITLES`와 마무리 카드만 글, 원본은 1.0배 이하, 이번 판은 음성 없이 CC0 배경음악 `VOICED`·`MOODS`), 워터마크 확인한 원본만(`sources.WATERMARK`)·글자 없는 구간(`CLEAN`), CC BY 표기는 영상 끝(`end_credit`), 교차검증 지적으로 문구만 다시 쓰는 `rework`(숫자는 EDL 사실과 대조, 대기열 폴더의 `segments.json`)
- `hashtags.py`: 해시태그 묶음 돌려 쓰기(고르기, 3일 뒤 인사이트 모으기, 낮은 묶음 교체)
- `publish.py`: 인스타그램 릴스 게시(R2 서명 주소 → 컨테이너 → 상태 확인 → 게시), 인사이트 조회, 만료 없는 시스템 사용자 토큰
- `carousel.py`: 카드뉴스 캐러셀 게시(R2 → 자식 컨테이너 → 동영상 자식 대기 → CAROUSEL 부모 → 대기 → 게시 → R2 정리, `publish.py`의 서명·상태 대기 재사용)
- `unpublish.py`: 계정 릴스 목록에서 중복 후보 찾기(`posts.json` 같은 kind+source, 캡션 첫 줄), 지정한 릴스 지우기(`DELETE /<IG_MEDIA_ID>`)
- `daily.py`: 매일 만들기(인사이트 모으기 → 만들기, 이미 게시한 날·커밋 없는 날 건너뜀)
- `variantqueue.py`: 변형 편 게시 전 검사(하위 프로세스) → 대기열 넣기, `gate.json`·`gate.jsonl` 기록, 게시 직전 재확인 함수 `gate_problem`
- `post.py`: 종류별 하루 한 편 게시(19:00 그날 개발 일지, 12:00 전후 비교 대기열(`var-` 항목 먼저, 올리기 전 `gate.json` 재확인, 전후 비교 편은 워터마크 확인 기록과 `render` 스펙이 없으면 `queue/failed/`로), `posts.json` 기록. 대기열 `meta.json`의 `plan_id`·`tags`가 있으면 기록에 옮긴다)
- `screens.py`, `capture/`: 화면 자동 캡처(가짜 API로 우리 화면을 찍고 달라진 것만 `worker/out/screens/auto/`에)
- `promoreel.py`, `imagegen/`: 가상 상품 홍보 릴스(구상 `claude -p` → FLUX 사진 → 서비스 홍보 영상 코드 → 12:00 대기열), 교차검증 지적으로 같은 사진에서 다시 만들기 `rework`
- `deploy/`: 매일 실행 설정(systemd 서비스·타이머)

## 규칙
- `worker/.venv`를 쓰고 worker의 `render`·`llm`·`plan` 모듈을 import해 재사용한다. worker 파일은 여기서 고치지 않는다.
- 이미지는 `worker/out/screens/auto/`(자동 캡처, 가짜 데이터·사람 없는 예시 미디어만)와 `worker/out/screens/public/`(사람이 수동 캡처를 보고 공개해도 된다고 옮긴 것)와 `SOURCE_CREDITS`에 있고 워터마크가 없다고 확인한(`WATERMARK`) 원본(사람이 나오지 않는 CC BY 영상)의 `worker/out/**/shorts/`, 가상 상품 릴스의 생성 사진(사람·글자·로고 없음, 사용자 결정 2026-12-14)만 쓴다. 가상 상품 릴스는 영상 내내 "가상 상품 · AI 예시"를, 캡션 첫 줄에 가상 브랜드 안내를 넣는다. 남의 영상 속 사람은 넣지 않는다. 재료 단계는 `.env`를 읽지 않는다. 게시 단계만 `devlog/.env`(비밀 값, git 무시)를 읽는다.
- 캡션 해시태그는 고정 `#CutPick #개발일지` + 묶음 3개(`hashtags.SETS`, 그날 `hashtags.json`에 기록). 게시 3일 뒤 조회수를 모아 낮은 묶음을 바꾼다(설계 9절). 인사이트 실패는 경고만 하고 게시는 계속한다. 인사이트를 모을 때 토큰을 `GET /me`로 확인하고, 실패하면 경고와 함께 `scripts/notify.sh`(없으면 건너뜀)로 알린다(토큰은 넣지 않는다). 쓴 원본은 출처를 붙인다: 개발 일지는 캡션에, 전후 비교는 영상 끝 마무리 카드에(제작자, 제목, 주소, CC BY 3.0, 편집됨, 사용자 결정 2026-12-17).
- 그날 커밋은 운영 폴더(`~/srv/short-form`) git 기록으로 센다. 운영 단위는 `git pull`을 하지 않고 운영 폴더 갱신은 `scripts/deploy.sh`로만 하므로, 배포하지 않은 커밋은 세지 않는다.
- 게시는 사람 확인 없이 자동이다(사용자 결정 2026-12-10). 캡션에 `#CutPick #개발일지`가 없으면 올리지 않는다.
- 변형(`var-`)은 게시 전 검사를 통과한 편만 넣는다. 통과·실패 모두 `out/gate.jsonl`에 한 줄(`at, batch, row, source, pass, failed, metrics, video_sha256, caption_sha256`, `harness/checks/post_check.py`가 읽는다), 실패는 `scripts/notify.sh`로 알리고 편 폴더는 그대로 둔다. 같은 배치의 같은 편이 `gate.jsonl`에 이미 있으면 다시 검사·알리지 않는다(다시 보려면 그 줄을 지운다). 항목 폴더의 `gate.json`과 sha256이 다르거나 없으면 `post.py`가 올리지 않고 `queue/failed/`로 옮긴 뒤 알린다. 넣을 때 캡션 바이트를 바꾸지 않는다. `out/queue/PAUSE-var` 파일이 있으면 넣지도 고르지도 않는다(다른 항목은 그대로, 지우면 다시 돈다). 3A 기간에는 `reelqueue.pick`이 `var-`를 먼저 고른다(하루 게시 수는 그대로)
- 배경음악은 넣지 않는다(2026-12-17 사용자 결정). 소리는 릴스 목소리(`tts.voice.REEL_STYLE`)와 짧은 효과음만이고 효과음은 음성보다 작게, 전체 −14 LUFS. 예외(2026-12-18 사용자 결정, 이쪽이 우선): 음성이 아예 없는 편(지금은 전후 비교)은 원본 분위기(`beforeafter.MOODS`)에 맞는 CC0 배경음악(worker `render.music`, 받기 `worker/scripts/fetch_music.sh`)을 반드시 깔고(앞 0.5초 페이드인, 끝 1.5초 페이드아웃), 곡 파일이 없으면 만들지 않는다(fail closed). 장면 전환 효과음은 넣지 않는다. 음악 출처는 끝 크레딧에 한 줄, 캡션에는 넣지 않는다. 효과음은 CC0만 쓰고, 더할 때는 페이지의 라이선스를 직접 확인해 `worker/assets/sfx/LICENSES.txt`와 `fetch_sfx.sh`(sha256)에 적는다.
- 문장(훅·자막·장면 문구·캡션)은 `studio/wording.py` 규칙(입말, 한 줄 한 생각, 서술어로 끝, 번역투·명사 나열·과장 금지)을 프롬프트에 넣고 기계 검사를 통과해야 한다.
- 모든 릴스는 올리기 직전 codex 교차검증을 통과해야 올린다. codex를 찾지 못하거나 실행이 실패해도 올리지 않는다(fail closed). var-는 `gate.json` 재확인 뒤에 하고, 지적을 받아도 다시 만들지 않는다.
- 테스트는 가짜 git·가짜 claude 실행기와 실제 FFmpeg로 돈다.
