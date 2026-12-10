# 개발 일지 해시태그 돌려 쓰기 구현 계획

허브: [루트 CLAUDE.md](../../CLAUDE.md)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 개발 일지 릴스의 해시태그를 묶음별로 돌려 쓰고, 게시물 조회수로 성과가 낮은 묶음을 바꾼다.

**Architecture:** 새 모듈 `devlog/hashtags.py`가 묶음 상태·고르기·인사이트 모으기·교체를 맡는다. `make`는 묶음을 골라 캡션에 넣고, `daily`는 만들기 전에 인사이트를 모으고 교체를 돌린다. `publish`의 검사는 고정 2개만 본다.

**Tech Stack:** Python, httpx(이미 사용), pytest

**Spec:** `docs/design/devlog-shorts.md` 9절(승인 2026-12-10)

## Global Constraints
- 고정 해시태그 `#CutPick #개발일지`. 묶음 A `#영상편집자동화 #숏폼편집 #모자이크편집`, B `#숏폼 #릴스 #영상편집`, C `#유튜브쇼츠 #쇼츠편집 #자동편집`(처음 active, 이 순서), D `#AI영상편집 #AI툴 #생산성`, E `#1인개발 #사이드프로젝트 #인디해커`, F `#크리에이터 #유튜버 #편집자`(waiting, 이 순서).
- 캡션 해시태그 줄: `"#CutPick #개발일지 " + 묶음 3개`(공백 하나로 잇는다).
- 인사이트는 게시 3일(72시간) 지난 날만, `metric=views,reach`, `graph.facebook.com` `v27.0`(publish.py의 `GRAPH`, `VERSION`), 헤더 `Authorization: Bearer`.
- 교체: active 모두 측정 3번 이상 → 꼴찌 평균 views < 1등 평균 × 0.8이면 꼴찌 → retired, waiting 첫 묶음 → active 끝. 한 번에 최대 하나.
- 인사이트 실패는 경고(표준 오류)만, 만들기·게시는 계속. 토큰·비밀 값은 출력하지 않는다. `.env`는 게시 단계 코드만 읽는다(사람·에이전트가 직접 읽지 않는다).
- 파일: `devlog/out/<날짜>/hashtags.json`, `devlog/out/<날짜>/insights.json`, `devlog/out/hashtag-sets.json`(모두 git 무시).
- 작업마다 `scripts/check.sh`. 문서 링크 규칙(허브 링크 1개, 다른 문서는 백틱).

## Review Focus
1. 손으로 올린 날(`published.json`에 `media_id` 없음, 예: 2026-12-10) → 인사이트를 부르지 않고 세지도 않는다. Task 1 테스트.
2. 인사이트 응답이 빈 `data`(문서상 값이 없으면 0이 아니라 빈 목록) → 그날은 저장하지 않고 다음에 다시 시도, 터지지 않는다. Task 1 테스트.
3. 권한 없음(400/403 응답) → 경고만, 그날 게시는 된다. Task 2 테스트.
4. 같은 날 `make`를 두 번 돌림 → 이미 고른 `hashtags.json`이 있으면 그 묶음을 그대로 쓴다(게시 기록이 엉키지 않게). Task 1 테스트.
5. waiting이 비었을 때 교체 조건 → 바꾸지 않는다. Task 1 테스트.

---

### Task 1: 해시태그 모듈

**Files:**
- Create: `devlog/hashtags.py`
- Test: `devlog/tests/test_hashtags.py`

**Interfaces:**
- Produces:
  - `CORE = "#CutPick #개발일지"`, `SETS: dict[str, str]`(A~F), `START = {"active": ["A","B","C"], "waiting": ["D","E","F"], "retired": []}`
  - `load_state(base: Path) -> dict`, `save_state(base: Path, state: dict) -> None`(`base`는 `devlog/out`)
  - `choose(base: Path, day_dir: Path) -> str`: 그날 묶음 id. `day_dir/hashtags.json`이 있으면 그 값. 없으면 active 중 게시 기록(다른 날 폴더 중 `hashtags.json`과 `published.json`의 `media_id`가 둘 다 있는 수)이 가장 적은 것, 같으면 active 순서 앞. 고른 값을 `day_dir/hashtags.json`에 쓴다.
  - `tag_line(set_id: str) -> str`: `CORE + " " + SETS[set_id]`
  - `collect(base: Path, fetch: Callable[[str], dict | None], now: datetime) -> int`: 3일 지난 날 중 `insights.json`이 없고 `media_id`·`hashtags.json`이 있는 날마다 `fetch(media_id)` → dict(`{"views": int, "reach": int}`)면 `insights.json`에 쓴다(None이면 건너뜀). 저장한 날 수를 돌려준다. 게시 시각은 `published.json`의 `at`.
  - `rotate(base: Path, today: date) -> str | None`: 교체 규칙. 바꾸면 상태 파일에 `{"date", "out", "in", "why"}` 기록을 `history`에 더하고 메시지, 아니면 None.

- [ ] **Step 1: 실패 테스트**: `test_choose_least_used_then_order`, `test_choose_reuses_existing_day_choice`, `test_tag_line`, `test_collect_skips_manual_and_recent`(media_id 없는 날, 3일 안 된 날은 fetch 안 부름), `test_collect_skips_empty_result`(fetch가 None → 파일 없음), `test_rotate_replaces_worst_below_80_percent`(A 100·B 90·C 70 각 3번 → C 빠지고 D 들어옴), `test_rotate_keeps_when_close`(C 85 → 그대로), `test_rotate_needs_three_each`, `test_rotate_no_waiting_left`.
- [ ] **Step 2: 실패 확인** — Run: `worker/.venv/bin/python -m pytest -q devlog/tests/test_hashtags.py` / Expected: FAIL(모듈 없음)
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인** — Run: `./scripts/check.sh` / Expected: 통과
- [ ] **Step 5: 커밋** — `feat(devlog): 해시태그 묶음 고르기·인사이트 모으기·교체`

### Task 2: 만들기·게시·매일 실행에 잇기

**Files:**
- Modify: `devlog/make.py`(`HASHTAGS` 상수 제거, `caption(script, m, track, tags: str)`, `make`가 `hashtags.choose(out.parent, out)`로 고른 묶음의 `tag_line`을 넣는다)
- Modify: `devlog/publish.py`(`check_caption`은 `hashtags.CORE` 포함 여부. `fetch_insights(cfg, client, media_id) -> dict | None`: `GET {GRAPH}/{VERSION}/{media_id}/insights?metric=views,reach`, 200이면 `{"views", "reach"}`, `data`가 비면 None, 200이 아니면 `PublishError`(상태 코드와 응답 앞 300자, 토큰 없음))
- Modify: `devlog/daily.py`(`run(..., collect: Callable[[Path], None] = _collect)`: 만들기 전에 부른다. `_collect(base)`는 설정을 읽어 `hashtags.collect`와 `hashtags.rotate`를 돌리고 교체 메시지를 출력. 어떤 예외든 "인사이트 건너뜀: …"을 표준 오류에 남기고 계속)
- Create: `devlog/scripts/check_insights.py`(가장 최근 `media_id` 하나로 인사이트를 불러 상태 코드와 지표 이름·값만 출력. 토큰 출력 금지)
- Modify: `docs/devlog-CLAUDE.md`(파일 목록에 `hashtags.py`, 규칙의 "고정 5개" 줄을 9절 요약으로), `docs/review-verification/` 기록은 출시 뒤
- Test: `devlog/tests/test_make.py`, `devlog/tests/test_publish.py`, `devlog/tests/test_daily.py`

- [ ] **Step 1: 실패 테스트**: `test_caption_uses_chosen_set`, `test_check_caption_requires_core_only`, `test_fetch_insights_parses_views_reach`(가짜 httpx 응답 `{"data":[{"name":"views","values":[{"value":120}]},{"name":"reach","values":[{"value":80}]}]}` → `{"views":120,"reach":80}`), `test_fetch_insights_empty_is_none`, `test_fetch_insights_error_raises`, `test_daily_collect_failure_still_posts`.
- [ ] **Step 2: 실패 확인** — Run: `worker/.venv/bin/python -m pytest -q devlog/tests` / Expected: 새 테스트 FAIL
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인** — Run: `./scripts/check.sh` / Expected: 통과
- [ ] **Step 5: 커밋** — `feat(devlog): 캡션 해시태그를 묶음으로 돌려 쓰고 매일 인사이트를 모은다`
