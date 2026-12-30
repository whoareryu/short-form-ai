# harness

허브: [루트 CLAUDE.md](../CLAUDE.md)

에이전트가 안전하게 일하고 스스로 결과를 확인하게 하는 장치를 둔다.

- `guardrails/`: 금지 동작을 막는 코드. Claude Code 권한은 `.claude/settings.json`에 둔다.
- 오케스트레이터: 메인 세션이 오케스트레이터다. 지침은 `.claude/rules/orchestrator.md`(기본 시스템 프롬프트에 덧붙는다. `settings.json`의 `agent` 키는 기본 프롬프트를 통째로 대체해 쓰지 않는다). 영역별 서브에이전트는 `.claude/agents/`의 `backend`, `frontend`, `worker`, `docs-keeper`, `verifier`이고, 서브에이전트는 다시 서브에이전트를 띄우지 않는다(`verifier`는 읽기·실행만).
- `checks/`: 자동 검증. 사람이 읽지 않아도 통과와 실패가 갈려야 한다.
  - `promo_check.py`: 사진 홍보 영상이 홍보 역할을 하는지 판정(받아쓰기·VAD는 CPU만). 저장소 루트에서 `worker/.venv/bin/python -m harness.checks.promo_check <reel.mp4> <storyboard.json|meta.json> [--json OUT] [--brand CutPick] [--model DIR] [--music-dir DIR] [--threshold 이름=값]`. 지표 이름(`line_match`, `hook_voiced`, `max_gap`, `sync_offset`, `cta_brand`, `total_seconds`, `cut_beat_offset`)은 설계 문서의 통과 조건이라 바꾸지 않는다. 기준값은 파일 안 `THRESHOLDS` 한곳에 둔다. 기준선은 `docs/review-verification/promo-check.md`
  - `explainer_check.py`: 설명 릴스(devlog/explainer) 음성·자막 판정. promo_check의 받아쓰기·글자 비교 함수와 `THRESHOLDS`를 그대로 쓰고 같은 지표 이름(`line_match`, `hook_voiced`, `max_gap`, `sync_offset`, `cta_brand`, `total_seconds`)으로 meta.json 시간표와 비교한다. 첫 음성은 1초 안(`EXTRA["hook_first"]`). `cut_beat_offset`은 배경음악이 없어 `not_applicable`로 적고 통과로 세지 않는다. `worker/.venv/bin/python -m harness.checks.explainer_check <reel.mp4> <meta.json> [--json OUT]`
  - `movie_check.py`: 영화 홍보 쇼츠 결과 폴더 판정(`movie_variants`, `movie_hooks_distinct`, `movie_first_distinct`, `movie_facts`, `total_seconds`, `rights_manifest`). 기준값은 파일 안 `THRESHOLDS`. 설계 `docs/design/movie-promo.md` 5장
  - `variant_check.py`: 커머스 변형 한 편의 목록(JSON) 판정(`product_fidelity`, `face_consistency`, `unknown_faces`, 보조 기록 `clip_i`). 샷은 DINOv2 ≥ τ(`product_tau`)이면서 제품 마스크(BiRefNet) 안 Lab 색 거리 ≤ `color_tau`여야 통과. `worker/.venv`로 돌고 DINOv2·SigLIP은 `devlog/imagegen/.venv`를 불러 CPU로 잰다(한 편 약 90초, BiRefNet 최대 6.8GB, 배경 제거 코드는 `studio/gen/matte.py`). 두 문턱은 `tools/variant_calib.py` 보정 세트의 동일 오류율 지점. 기록 `docs/review-verification/commerce-ax.md` 2C
  - `disclosure_check.py`: 변형 영상 표시 판정(`disclosure_present` = 1.0). 메타(`disclosure.ai`·`ad`, 배지 문구·0초~끝 구간), 캡션 첫 줄("AI"·"광고"), 배지 영역 화소(같은 함수로 다시 그린 배지의 글자 안쪽 노랑·어두운 바탕을 초당 2장 전 구간 비교). 문구의 법적 충분성은 사람이 정한다
  - `prepost_check.py`: 변형 편 폴더 하나의 게시 전 검사(로드맵 3A, 설계 `docs/design/commerce-3a-posting.md` 4장). 싼 것부터 `no_payment`·`plan_link`(`loop_check.plan_link_problem`)·`caption_core`(`devlog.publish.check_caption`) → `disclosure_check` → `rights_check` → `promo_check`(다섯 지표) → `variant_check`를 하위 프로세스로 차례로 돌리고 하나라도 실패하면 뒤는 건너뛴다. 기준값은 각 검사 파일 그대로. `--json` 결과 `{pass, failed, metrics, skipped, video_sha256, caption_sha256}`
  - `llm_prompt_check.py`: 숏폼 나누기·말 판정 프롬프트 sha256마다 평가 기록(`evalsets/llm/records.jsonl`)이 있어야 통과(`scripts/check.sh`). `pass`·`baseline` 줄은 세트 해시가 `evalsets/llm/cases.json`과 같고 목록·기록 모두 검수 완료 사례 40개 이상일 때만 친다. `llm_eval record-pending --by 이름`(기준선 전 평가 대기)은 사람이 직접 실행·승인하고 에이전트는 실행하지 않는다. 기록 파일을 손으로 고치지 않는다. 해시는 `tools/evalkit/llmprompt.py`, 평가 세트 실행기는 `tools/evalkit/llm_eval.py`(설계 `docs/design/eval-harness.md` 7장)
  - `post_check.py`: 3A 게시 판정(`posts_published` ≥ 7, `posts_ungated` = 0, `daily_extra` ≤ 1). `posts.json`과 `gate.jsonl`·게시 폴더 sha256을 대조한다. `[--base devlog/out] [--since] [--date] [--json OUT]`
- `tests/`: 하네스 테스트(`worker/.venv`로 돈다, `scripts/check.sh`가 돌린다). 받아쓰기는 가짜로 넣고 길이·박자는 실제 FFmpeg로 본다. `test_import_direction.py`는 의존 방향(harness → studio·devlog만, studio는 devlog를 부르지 않고, worker는 셋 다 부르지 않는다)을 지킨다. `test_studio_devlog_sync.py`는 그래서 studio가 따로 둔 배지 그림(`_pill`)·끝 문구가 devlog 원본과 같은지, 두 쪽 캡션에 곡 출처 줄이 없는지(배경음악 없음) 본다.
- `tools/`: 에이전트가 호출하는 도구. `evalkit/`는 planA 11장 합격 기준 평가(영상 폴더로 AI 초안 `draft`, 라벨 후보 `candidates`, 검수 화면 `review`(+`review.html`), 지표 표 `evaluate`(`reviewed: true`인 절만 정답), 기준값은 `metrics.py`의 `THRESHOLDS`). 설계 `docs/design/eval-harness.md`
  - `update_readme_progress.py`: `README.md`의 `<!-- progress:start -->` ~ `<!-- progress:end -->` 영역만 다시 쓴다(시작일 2026-12-01부터 며칠째, 머지된 PR 수, 최근 7일 머지된 PR 최대 15개). PR은 `gh pr list --state merged`, 오프라인은 `--prs-json`. 내용이 같으면 쓰지 않는다. 매주 월요일 09:00 운영 PC 사용자 타이머 `harness/deploy/cutpick-readme-weekly.timer`가 `harness/tools/readme_weekly.sh`로 돌려 사용자 gh 계정으로 PR·자동 머지를 건다(Actions 봇 PR은 필수 검사 `check`와 연결되지 않아 쓰지 않는다)
  - `explainer_daily.sh`: 매일 설명 릴스 감싸개. 운영 폴더(`~/srv/short-form`)에서 `devlog.explainer.daily`를 돌린다(인스타에 올리지 않는다). 매일 06:00 운영 PC 사용자 타이머 `harness/deploy/cutpick-explainer-daily.timer`가 부른다

규칙

- 같은 실수가 반복되면 문장 지시를 늘리지 말고 `checks/`의 검사로 막는다.
- 검사를 추가할 때는 위반 사례에서 실제로 실패하는지 확인한다.
- harness는 studio·devlog를 불러 써도 되지만 반대는 안 된다. 제품 코드가 검사와 같은 판정을 써야 하면 그 함수를 studio로 옮기고 여기서 가져다 쓴다.
