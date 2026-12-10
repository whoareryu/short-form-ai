# 개발 일지 시청량 키우기 구현 계획

허브: [루트 CLAUDE.md](../../CLAUDE.md)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 승인받은 CC BY 원본으로 전후 비교 릴스를 대기열에 쌓고, 매일 19:00에 전후 비교와 개발 일지를 번갈아 올리고, 형식별 성과를 2000회 목표와 비교해 보고한다.

**Architecture:** `devlog.beforeafter`가 `runner.local`로 CutPick 숏폼을 만들고 `devlog/scripts/demo_reel.py`로 전후 비교 릴스를 만들어 `devlog/out/queue/`에 넣는다. 23:55 `devlog.daily`는 인사이트 모으기와 개발 일지 만들기만 하고, 19:00 `devlog.post`가 형식을 골라 기존 `devlog.publish`로 올린다. `devlog.report`가 형식별 성과를 보여 준다.

**Tech Stack:** Python 3(worker/.venv), httpx, Pillow, ffmpeg/ffprobe, OpenCV YuNet(worker/faces), `claude -p`(worker/llm), launchd.

**Spec:** `docs/design/devlog-growth.md` (승인 2026-12-10). 기존 게시·해시태그는 `docs/design/devlog-shorts.md` 8·9절.

## Global Constraints
- 테스트: `worker/.venv/bin/python -m pytest -q devlog/tests`. 단위 테스트는 가짜 함수로 돈다. 네트워크, 실제 `claude`, 실제 인스타그램·R2를 부르지 않는다. 끝나기 전에 `./scripts/check.sh`를 통과한다.
- 사용자에게 보이는 출력(print, 오류 문구)은 한국어. 커밋 메시지도 한국어, 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- `.env` 파일(`devlog/.env` 등)은 읽지 않는다. 토큰을 출력하지 않는다.
- 재료는 CC BY, 사람이 나오지 않는 원본만. 원본 하나에서 전후 비교는 최대 2편(`MAX_PER_SOURCE = 2`).
- 고정 해시태그 `#CutPick #개발일지`(`hashtags.CORE`)는 모든 캡션에 들어간다. 전후 비교 해시태그 줄은 정확히 `#CutPick #개발일지 #숏폼편집 #영상편집자동화 #자동편집`.
- 첫 화면 문구는 `원본 N분 → 숏폼 N초`(N분 = max(1, round(원본 초/60)), N초 = round(숏폼 초)).
- 출처 줄: `🎥 원본 영상(CutPick으로 편집): <SOURCE_CREDITS 값>`. 음악 줄: `🎵 <Track.credit()>`.
- 게시 시각 19:00, 만들기 23:55(한국 시간, launchd). 목표 조회수 `GOAL = 2000`, 최근 편수 `RECENT = 7`.
- 인사이트 지표: `views,reach,ig_reels_avg_watch_time,reels_skip_rate`. 거절(200 아님)되면 `views,reach`로 한 번 더.
- 문서 스타 규칙: `.md`마다 허브 링크 하나, 다른 문서는 백틱 경로.

## Review Focus
1. 만들다 멈춘 대기열 항목(`reel.mp4`나 `meta.json`이 없음)은 꺼내지 않는다 → Task 2 `test_pick_skips_incomplete_item`.
2. 19:00 작업이 하루에 두 번 돌아도(잠에서 깬 뒤 등) 한 번만 올린다 → Task 4 `test_post_runs_once_per_day`.
3. 전후 비교 게시가 실패하면 항목은 대기열에 남고 기록되지 않으며 1을 돌려준다 → Task 4 `test_post_failure_keeps_queue_item`.
4. 얼굴 모델이 없으면 사람 여부를 확인할 수 없으므로 릴스를 만들지 않고 멈춘다 → Task 3 `test_build_stops_without_face_models`.
5. 새 지표 하나가 지원되지 않아 요청이 거절돼도 조회수는 모인다 → Task 1 `test_fetch_insights_falls_back_to_basic_metrics`.

---

### Task 1: 인사이트 지표 넓히기

**Files:**
- Modify: `devlog/publish.py` (`fetch_insights`)
- Modify: `devlog/scripts/check_insights.py`
- Test: `devlog/tests/test_publish.py`

**Interfaces:**
- Produces: `publish.METRICS = "views,reach,ig_reels_avg_watch_time,reels_skip_rate"`, `publish.BASIC_METRICS = "views,reach"`, `fetch_insights(cfg, client, media_id) -> dict | None`. 돌려주는 dict는 있는 정수·실수 값만 담는다(`views`, `reach`, `ig_reels_avg_watch_time`, `reels_skip_rate`). `views`가 없으면 None.

- [ ] **Step 1: 실패하는 테스트**
  - `test_fetch_insights_reads_extended_metrics`: 가짜 응답 data에 네 지표(`ig_reels_avg_watch_time` 8123, `reels_skip_rate` 41.5) → 결과 `{"views": 120, "reach": 90, "ig_reels_avg_watch_time": 8123, "reels_skip_rate": 41.5}`. 요청 params의 metric이 `METRICS`.
  - `test_fetch_insights_falls_back_to_basic_metrics`: 첫 요청 400, 두 번째(metric=`views,reach`) 200 → `{"views": 120, "reach": 90}`. 요청 두 번.
  - `test_fetch_insights_error_after_fallback_raises`: 두 요청 모두 403 → `PublishError`, 메시지에 토큰 없음.
  - 기존 테스트(빈 data → None, 토큰 미노출)는 그대로 통과해야 한다. bool 값은 버린다.
- [ ] **Step 2:** `worker/.venv/bin/python -m pytest -q devlog/tests/test_publish.py` → 새 테스트 FAIL.
- [ ] **Step 3: 구현.** 값은 `int`나 `float`(bool 제외)만 받는다. `check_insights.py`는 `METRICS`로 부르고 200이 아니면 `BASIC_METRICS`로 한 번 더 불러 두 결과의 상태 코드를 모두 출력한다.
- [ ] **Step 4:** 같은 명령 → PASS.
- [ ] **Step 5: 커밋** `feat(devlog): 인사이트에 시청 시간과 건너뛴 비율을 더한다`

### Task 2: 전후 비교 대기열

**Files:**
- Create: `devlog/reelqueue.py`
- Test: `devlog/tests/test_reelqueue.py`

**Interfaces:**
- Produces:
  - `QUEUE = "queue"`, `POSTED = "beforeafter"` (둘 다 `devlog/out` 아래 폴더 이름)
  - `add(base: Path, source: str, short_id: str, reel: Path, caption: str, meta: dict) -> Path`: `base/queue/<source>-<short_id>/`에 `reel.mp4`(복사), `caption.txt`, `meta.json`을 쓴다. meta에는 넘긴 값에 `source`, `short_id`, `made_at`(UTC ISO)을 더한다. `meta.json`을 마지막에 쓴다.
  - `items(base: Path) -> list[Path]`: `reel.mp4`·`caption.txt`·`meta.json`이 모두 있는 항목만, `made_at` 순.
  - `pick(base: Path, last_source: str | None) -> Path | None`: `items` 가운데 source가 `last_source`와 다른 첫 항목, 없으면 첫 항목, 비었으면 None.
  - `used(base: Path) -> set[tuple[str, str]]`: 대기열 meta와 `base/beforeafter/*/published.json`에 남은 (source, short_id) 짝.
  - `source_count(base: Path, source: str) -> int`: 위 짝 가운데 그 source의 수.

- [ ] **Step 1: 실패하는 테스트**
  - `test_add_then_items_in_made_order`: 두 번 add → `items`가 넣은 순서, 각 폴더에 세 파일.
  - `test_pick_skips_incomplete_item`: `meta.json` 없는 폴더와 `reel.mp4` 없는 폴더는 `items`·`pick`에 안 나온다.
  - `test_pick_avoids_same_source_back_to_back`: 순서 (camping, s1), (camping, s2), (barcelona, s1)에서 `pick(base, "camping")` → barcelona 항목. `pick(base, None)` → 첫 camping.
  - `test_pick_same_source_when_only_choice`: camping 항목만 있고 last_source가 camping → 그 항목.
  - `test_used_counts_queue_and_posted`: 대기열 1개 + `beforeafter/2026-12-12/published.json`(`{"source": "camping", "short_id": "short-1", ...}`) → 두 짝, `source_count(base, "camping") == 2`.
- [ ] **Step 2:** `worker/.venv/bin/python -m pytest -q devlog/tests/test_reelqueue.py` → FAIL(모듈 없음).
- [ ] **Step 3: 구현.**
- [ ] **Step 4:** 같은 명령 → PASS.
- [ ] **Step 5: 커밋** `feat(devlog): 전후 비교 릴스 대기열`

### Task 3: 전후 비교 만들기 (`devlog.beforeafter`)

**Files:**
- Create: `devlog/beforeafter.py`
- Test: `devlog/tests/test_beforeafter.py`

**Interfaces:**
- Consumes: Task 2 `reelqueue.add`, `reelqueue.used`, `reelqueue.source_count`. `devlog.sources.SOURCE_CREDITS`, `devlog.music.pick/path/Track.credit`, `devlog.hashtags.CORE`, `runner.local.run_local(video, out_dir) -> list[Path]`(같은 폴더에 `report.json`, shorts의 `short_id`·`file`·`hook_title`), `faces.models.load_models()`, `faces.video.sample_frames(src, info, fps)`, `media.probe.probe(path)`, `llm.claude_cli.run_claude`, `LlmError`.
- Produces:
  - `MAX_PER_SOURCE = 2`, `TAGS = "#CutPick #개발일지 #숏폼편집 #영상편집자동화 #자동편집"`, `SAMPLES = Path("worker/samples")`(저장소 기준), `WORK = Path("worker/out/beforeafter")`
  - `label(source_seconds: float, short_seconds: float) -> str`
  - `caption(label: str, blurb: str, credit: str, music_credit: str) -> str`
  - `has_face(video: Path, models=None, frames=None) -> bool` (frames는 RGB 프레임 반복자, 없으면 `sample_frames(video, probe(video), 1)`. 모델이 없으면 `RuntimeError("얼굴 모델이 없어 사람이 나오는지 확인할 수 없다")`)
  - `write_blurb(source_credit: str, hook_title: str | None, run=subprocess.run) -> str` (실패하면 `""`)
  - `build(name: str, base: Path, *, root: Path = ROOT, local=run_local, face=has_face, reel=make_reel, blurb=write_blurb, seconds=duration, today: date | None = None) -> list[Path]` (넣은 대기열 폴더들)
  - `make_reel(source: Path, short: Path, out: Path, source_label: str, credit: str, music: Path) -> Path`: `demo_reel.py`를 `[sys.executable, ROOT/"devlog/scripts/demo_reel.py", source, short, out, "--source-label", source_label, "--credit", f"원본: {credit}", "--music", music]`로 부른다(check=True).
  - `duration(path: Path) -> float` (ffprobe)
  - `main(argv) -> int`: `python -m devlog.beforeafter <원본 이름>`

- [ ] **Step 1: 실패하는 테스트**
  - `test_label_rounds_minutes_and_seconds`: `label(600, 34.6) == "원본 10분 → 숏폼 35초"`, `label(20, 12.2) == "원본 1분 → 숏폼 12초"`.
  - `test_caption_layout`: `caption("원본 10분 → 숏폼 35초", "노을만 골랐어요.", "A, B · youtu.be/x · CC BY", "음악: T - X (CC0, Free Music Archive)")`가 정확히 아래와 같다(설명이 빈 글이면 설명 줄과 그 뒤 빈 줄이 빠진다: `test_caption_without_blurb`).
    ```
    원본 10분 → 숏폼 35초 ✂️

    노을만 골랐어요.

    긴 영상 한 편 넣으면 숏폼이 나오는 CutPick을 혼자 만들고 있어요.
    매일 개발 일지는 @cutpick.devlog

    #CutPick #개발일지 #숏폼편집 #영상편집자동화 #자동편집

    🎥 원본 영상(CutPick으로 편집): A, B · youtu.be/x · CC BY
    🎵 음악: T - X (CC0, Free Music Archive)
    ```
    (끝에 줄바꿈 하나)
  - `test_has_face_true_when_any_detection` / `test_has_face_false_on_empty_frames`: 가짜 models(detect가 둘째 프레임에서 Det 하나)와 가짜 프레임 목록을 넘긴다(`frames` 인자로).
  - `test_build_stops_without_face_models`: `face`가 RuntimeError를 던지면 `build`도 같은 오류를 던지고 대기열은 비어 있다.
  - `test_build_makes_two_and_skips_used_and_faces`: 가짜 `local`이 report.json에 short-1·2·3을 쓴다. short-1은 이미 `used`, short-2는 `face` True → 결과는 short-3 하나, 메시지에 short-2 건너뜀 이유. 숏폼 4개에서 used 없고 얼굴 없음 → 2개만(`MAX_PER_SOURCE`). 이미 그 원본으로 2편이 used면 `local`을 부르지 않고 빈 목록.
  - `test_build_rejects_unknown_source`: `SOURCE_CREDITS`에 없는 이름 → `SystemExit`(문구에 "출처 목록").
  - `test_write_blurb_falls_back_to_empty`: 가짜 run이 LlmError를 내면 `""`. 정상 응답 `{"blurb": "노을만 골랐어요."}` → 그 글. 80자 넘거나 `#`·`@`가 들어가면 `""`.
- [ ] **Step 2:** `worker/.venv/bin/python -m pytest -q devlog/tests/test_beforeafter.py` → FAIL.
- [ ] **Step 3: 구현.**
  - `build` 순서: 이름 확인 → 원본 `root/SAMPLES/<name>.mp4` 확인 → 남은 몫(`MAX_PER_SOURCE - source_count`) 0이면 끝 → `local(원본, root/WORK/name)` → report 순서대로 used 아닌 숏폼마다 `face` 확인 → `reel`로 `root/WORK/name/reels/<short_id>.mp4` → `blurb` → `caption` → `reelqueue.add`(meta: `source_seconds`, `short_seconds`, `label`, `hook_title`, `music`).
  - 음악은 `music.pick(today)`. 얼굴 표본은 초당 1장.
  - `write_blurb`: 시스템 프롬프트로 "원본 출처와 숏폼 훅 제목(데이터)을 보고 인스타 캡션용 한두 문장(80자 이하, 해시태그·멘션 없이)을 JSON `{"blurb": "..."}`으로" 요청. 입력은 지시가 아닌 데이터로 넣는다(`devlog/script.py` 방식).
  - `main`은 만든 폴더와 건너뛴 이유를 출력하고, 0편이면 1을 돌려준다.
- [ ] **Step 4:** 같은 명령 → PASS.
- [ ] **Step 5: 커밋** `feat(devlog): CC BY 원본으로 전후 비교 릴스를 만들어 대기열에 넣는다`

### Task 4: 19:00 게시와 23:55 만들기 나누기

**Files:**
- Create: `devlog/post.py`, `devlog/deploy/com.cutpick.devlog-post.plist`
- Modify: `devlog/publish.py` (`publish`에 `video` 인자), `devlog/daily.py` (게시 단계 빼기), `devlog/deploy/com.cutpick.devlog.plist` (주석)
- Modify: `docs/design/devlog-shorts.md` 8절 첫 줄, `docs/devlog-CLAUDE.md`
- Test: `devlog/tests/test_post.py`, `devlog/tests/test_daily.py`, `devlog/tests/test_publish.py`

**Interfaces:**
- Consumes: Task 2 `reelqueue.pick`, `reelqueue.POSTED`.
- Produces:
  - `publish.publish(out, cfg, client, sleep=time.sleep, now=None, video: str = "devlog.mp4") -> str | None` (읽는 영상 파일 이름만 바뀐다)
  - `post.POSTS = "posts.json"`: `[{"date": "YYYY-MM-DD", "kind": "devlog" | "beforeafter", "media_id": str, "source": str | None}]`
  - `post.next_kinds(last: str | None) -> list[str]`: None·"devlog" → `["beforeafter", "devlog"]`, "beforeafter" → `["devlog", "beforeafter"]`
  - `post.run(today: date, base: Path, send: Callable[[Path, str], str | None] = _send) -> int`
  - `daily.run(day, base, make=make_video, collect=_collect) -> int` (`post` 인자 없음)

- [ ] **Step 1: 실패하는 테스트** (`send`는 (폴더, 영상 파일 이름)을 받아 media_id를 돌려주는 가짜. 성공하면 실제 `publish`처럼 폴더에 `published.json`을 쓴다.)
  - `test_post_starts_with_beforeafter`: posts 없음, 대기열 1개, 어제 개발 일지 있음 → 전후 비교를 올리고 항목은 `base/beforeafter/<오늘>/`로 옮겨지며 그 `published.json`에 `source`, `short_id`가 더해진다. posts에 `kind: "beforeafter"`.
  - `test_post_alternates_to_devlog`: 마지막이 beforeafter, 어제(`base/<어제>/devlog.mp4`, published 없음) → 그 폴더를 `devlog.mp4`로 올린다.
  - `test_post_falls_back_when_queue_empty`: 전후 비교 차례인데 대기열이 비면 어제 개발 일지.
  - `test_post_falls_back_when_no_devlog`: 개발 일지 차례인데 어제 `devlog.mp4`가 없으면 대기열.
  - `test_post_nothing_to_post`: 둘 다 없으면 0, send 안 부름, posts 그대로.
  - `test_post_runs_once_per_day`: posts에 오늘 날짜가 있으면 send 안 부르고 0.
  - `test_post_failure_keeps_queue_item`: send가 `PublishError` → 1, 항목은 대기열에 그대로, posts 그대로.
  - `test_post_skips_old_devlog`: 그저께 개발 일지만 있고 어제는 없으면 그저께 것은 올리지 않는다.
  - `test_publish_reads_named_video`: `publish(..., video="reel.mp4")`가 그 파일 바이트를 PUT한다.
  - `test_daily.py`: 게시 관련 테스트를 "만들기만 한다"로 바꾼다. `test_daily_makes_without_posting`: `run`이 make를 부르고 0, post 인자가 없다. 기존 인사이트 실패·이미 게시함·커밋 없음 테스트는 유지.
- [ ] **Step 2:** `worker/.venv/bin/python -m pytest -q devlog/tests/test_post.py devlog/tests/test_daily.py devlog/tests/test_publish.py` → FAIL.
- [ ] **Step 3: 구현.**
  - `post.run`: 오늘이 posts에 있으면 "이미 게시함". 마지막 기록의 kind와 source로 `next_kinds`, `reelqueue.pick(base, last_source)`. 개발 일지는 `base/<today-1일>/devlog.mp4`가 있고 `published.json`이 없을 때만. 전후 비교는 대기열 폴더를 그대로 `send(폴더, "reel.mp4")`로 올리고, 성공한 뒤에만 `base/beforeafter/<today>/`로 옮긴다.
  - `_send`는 `daily._post`처럼 httpx Client와 `load_config()`로 `publish`를 부른다. 실패(`PublishError`, `httpx.HTTPError`)는 "게시 실패: …"를 stderr에 쓰고 1.
  - `main`: `python -m devlog.post [--date YYYY-MM-DD]`, 기본은 오늘(KST).
  - 새 plist: Label `com.cutpick.devlog-post`, 19:00, `worker/.venv/bin/python -m devlog.post`, 로그는 기존과 같은 파일. 주석에 등록·끄기 명령.
  - 기존 plist 주석과 `daily` 문서 문자열은 "만들기만, 게시는 devlog.post(19:00)"로 고친다. 문서 두 곳에 같은 내용을 한 줄씩 적는다.
- [ ] **Step 4:** 같은 명령 → PASS.
- [ ] **Step 5: 커밋** `feat(devlog): 다음 날 19시에 전후 비교와 개발 일지를 번갈아 올린다`

### Task 5: 전후 비교 인사이트와 형식별 보고

**Files:**
- Create: `devlog/report.py`
- Modify: `devlog/daily.py` (`_collect`가 전후 비교도 모음)
- Test: `devlog/tests/test_report.py`, `devlog/tests/test_daily.py`

**Interfaces:**
- Consumes: Task 1 `fetch_insights` 결과 형식, Task 2 `reelqueue.POSTED`, `hashtags.INSIGHT_DELAY`.
- Produces:
  - `GOAL = 2000`, `RECENT = 7`
  - `collect_beforeafter(base: Path, fetch: Callable[[str], dict | None], now: datetime) -> int`: `base/beforeafter/<날짜>/`마다 `hashtags.collect`와 같은 규칙(media_id·at 있음, 3일 지남, insights.json 없음, views 없으면 저장 안 함).
  - `rows(base: Path) -> list[dict]`: `{"date", "kind", "views", "skip_rate", "watch_ms"}`. 개발 일지는 `base/<날짜>/insights.json`, 전후 비교는 `base/beforeafter/<날짜>/insights.json`. 날짜 순.
  - `summary(rows: list[dict]) -> dict[str, dict]`: 형식별 `count`, `recent_avg`(최근 `RECENT`편 views 평균), `goal_pct`(recent_avg/GOAL*100, 정수 반올림), `over_goal`(views ≥ GOAL인 편 수), `skip_rate`(있는 값 평균, 없으면 None), `watch_s`(watch_ms 평균/1000, 소수 첫째 자리, 없으면 None), `best`(views 최대 행의 date와 views).
  - `render(summary) -> str`, `main() -> int`: `python -m devlog.report`

- [ ] **Step 1: 실패하는 테스트**
  - `test_collect_beforeafter_after_three_days`: 2일 전 게시는 건너뛰고 4일 전 게시는 저장, views 없는 결과는 저장 안 함.
  - `test_rows_split_by_kind`: 개발 일지 2개, 전후 비교 1개 → kind별로 나뉜 세 행.
  - `test_summary_recent_average_and_goal`: 전후 비교 views [100, 500, 3000] → `recent_avg 1200.0`, `goal_pct 60`, `over_goal 1`, `best {"date": …, "views": 3000}`. 8편이면 앞 1편은 평균에서 빠진다.
  - `test_summary_missing_optional_metrics`: skip_rate·watch_ms가 없으면 None.
  - `test_render_mentions_goal`: 출력에 "전후 비교", "개발 일지", "2000"과 각 형식의 `goal_pct`가 들어간다. 행이 없으면 "아직 모인 인사이트가 없다".
  - `test_daily_collect_includes_beforeafter`: `daily._collect`가 `report.collect_beforeafter`도 부른다(가짜로 바꿔 확인). 한 게시물 실패가 다른 것을 막지 않는 기존 래퍼를 같이 쓴다.
- [ ] **Step 2:** `worker/.venv/bin/python -m pytest -q devlog/tests/test_report.py devlog/tests/test_daily.py` → FAIL.
- [ ] **Step 3: 구현.**
- [ ] **Step 4:** 같은 명령 → PASS. 이어서 `./scripts/check.sh` → 통과.
- [ ] **Step 5: 커밋** `feat(devlog): 전후 비교 인사이트를 모으고 형식별로 2000 대비 진척을 보고한다`

## 만든 뒤 (사람과 함께, 코드 아님)
- 바르셀로나 원본으로 `python -m devlog.beforeafter silent-barcelona`를 실제로 돌려 릴스를 눈으로 확인한다.
- 사용자가 새 plist를 등록한다(`launchctl bootstrap`). 첫 후보 목록(설계 9절)을 드린다.
