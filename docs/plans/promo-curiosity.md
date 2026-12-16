# 홍보 영상 "궁금해서 검색하게" 구현 계획

허브: [루트 CLAUDE.md](../../CLAUDE.md)

상태: 승인됨 (2026-12-15, 설계 8장 질문은 추천안대로). 1-1단계 무음 잘라내기부터 시작한다.

**목표:** 사진 홍보 영상과 devlog 가상 상품 릴스가 훅을 읽고, 음성이 끊기지 않고, 빠른 비트에 컷을 맞추고, 끝에서 검색을 유도한다. 완료는 검사 도구 지표로 판정한다.

## 공통 약속
- 지표와 기준값(설계 3장 그대로): `line_match` 문장별 CER ≤ 0.15, `hook_voiced` 참(첫 2초), `max_gap` ≤ 0.8초, `sync_offset` ≤ 0.3초, `cta_brand` 참(devlog), `total_seconds` ≤ 20초, `cut_beat_offset` 중앙값 ≤ 0.12초.
- 검사 도구: `harness/checks/promo_check.py`(PR #28, 브랜치 `feat/promo-check`). 이 계획을 시작할 때 그 PR이 머지돼 있어야 한다. 실행 명령: `worker/.venv/bin/python -m harness.checks.promo_check <reel.mp4> <storyboard|meta.json> [--threshold 이름=값]`. 기준선은 PR #28 의 `docs/review-verification/promo-check.md`.
- `cut_beat_offset`의 한계: 검사 도구는 지금 곡 파일에서 박자를 추정한다. 140BPM에서는 무작위 컷도 중앙값이 약 0.107이라 기준 0.12 통과가 우연 수준이다. 곡 목록에 BPM·첫 박이 들어간 뒤(5단계) 검사 도구가 그 값으로 판정하게 바꾸기 전까지는 이 지표 통과를 근거로 삼지 않는다(설계 Q9).
- 통과율: 같은 입력으로 **5편**. 프로그램 지표(`hook_voiced`, `max_gap`, `sync_offset`, `total_seconds`, `cut_beat_offset`, devlog `cta_brand`)는 5편 모두, `line_match`는 5편 중 4편 이상에서 모든 문장 통과(설계 Q6).
- 고정 입력:
  - 서비스: 사진 세트 하나 + 프롬프트 하나. 사진은 대기열 편 `devlog/out/queue/promo-20261214-f21df404-1/photos/`(생성 사진, 사람·글자 없음)를 복사해 쓰고, 프롬프트는 그 편 `meta`의 `concept.prompt`. 복사 위치는 git 무시 폴더(`worker/out/promo-eval/` 안)로 한다.
  - devlog: `python -m devlog.promoreel`의 구상 단계를 건너뛰고 위 구상·사진을 그대로 넣는 시험용 진입점(테스트 보조 함수 또는 `--concept <meta.json>` 같은 인자, 만드는 사람이 정함). 매번 FLUX를 돌리지 않는다.
- 단계마다: 단위 테스트(가짜 TTS·가짜 claude, 실제 FFmpeg) 통과 → `scripts/check.sh` 통과 → 해당 단계의 실제 생성물 지표. 검사·테스트 기준을 약화하지 않는다. 검사 도구가 틀렸다고 보이면 고치기 전에 사람에게 알린다.
- 지표 결과(편마다 지표 값, 통과율)는 단계마다 `docs/review-verification/promo-curiosity.md`에 실제로 돌린 것만 적는다.
- 설치·곡/모델 받기는 사용자 승인 뒤에만. 운영 컨테이너·운영 작업자는 직접 멈추거나 켜지 않는다.

## 1단계: 기준선 (끝남, PR #28)
- 지금 코드로 만든 두 편(대기열 22.7초 편과 23.6초 편)의 기준선이 PR #28 `docs/review-verification/promo-check.md`에 있다: `line_match` 0.0 통과, `hook_voiced` 실패, `max_gap` 4.19/3.52초, `sync_offset` 0.88/0.86초, `cta_brand` 실패, `total_seconds` 22.7/23.6초, `cut_beat_offset` 0.119/0.117(우연 수준).
- 원인: Supertonic wav 앞 0.34~0.64초·뒤 0.4~0.8초 무음(설계 1장·4.0).

## 1-1단계: 합성 음성 앞뒤 무음 잘라내기 (작업자, 계약 변경 없음)
가장 작고 효과가 커서 계약 넓히기보다 앞에 둔다.
- 할 일
  - `worker/tts/voice.py`: `Voice._wav`가 앞뒤 무음을 잘라 캐시에 넣는다(`TRIM_DB`, `TRIM_LEAD_MS`, `TRIM_TAIL_MS`, 설계 4.0). `seconds`와 `synth`가 모두 잘라낸 소리를 쓴다.
  - `worker/tts/fit.py`: `VOICE_DELAY` 0.2 → 0.1, `SCENE_PAD` 0.6 → 0.2. 이 단계에서는 늘리기만 하는 규칙은 그대로 둔다(줄이기는 3단계).
- 검증
  - 단위: 가짜 엔진이 앞뒤 무음을 붙인 wav → `seconds` = 소리 길이 + 여유, `synth` wav 길이와 같다. 전부 무음이면 0.1초. 기존 `test_tts_voice.py`·`test_tts_fit.py`를 새 상수로 고친다.
  - 실제 모델로 문장 몇 개를 잘라 보고 앞뒤 무음·자음 잘림을 듣고 상수를 확정한다.
  - 지표(통과 조건): 기준선의 **두 영상 입력**(같은 구성표·사진)으로 다시 만들어 `promo_check`로 잰다. `sync_offset` ≤ 0.3초 통과, `max_gap`은 기준선 4.19/3.52초에서 얼마나 줄었는지 수치를 검증 기록에 남긴다(구성표 `seconds`가 음성보다 긴 장면은 3단계 전까지 남으므로 0.8 통과는 이 단계 조건이 아니다). `line_match`가 나빠지지 않았는지(0.15 이하 유지)도 본다.
- 같은 단계에서 실제 모델 확인: F1 속도 1.05·1.15에서 16자 훅 길이, "CutPick" 발음(받아써서 확인), "이 사진 4장으로 광고가 될까?"의 "4장" 읽기, 지금 곡 4곡의 BPM·첫 박(검사 도구 `estimate_beats`로). 결과로 설계 4.4 속도와 7.3 "CutPick" 처리를 확정해 사람에게 알린다.
- 결과(2026-12-15, `docs/review-verification/promo-curiosity.md`): 앞쪽 말 시작을 연속 5창으로 판정하고 `VOICE_DELAY`를 0.05로 바꾼 최종 코드로 두 편 5편씩 `sync_offset` 0.124~0.240(10/10), `line_match` 0.0(10/10) 통과. `max_gap`은 4.19 → 3.71~4.06·3.52 → 3.58~3.94로 거의 그대로(장면 길이가 LLM 값 그대로, 3단계 몫). 3단계는 지연 0.05 위에서 한다.

## 2단계: 계약 넓히기 (백엔드·스키마·작업자 검사 규칙)
- 할 일: 장면 `seconds` 하한 1.5, 전체 하한 8, 선택 키 `hook_seconds`(1.2~6, 기본 1.5)를 백엔드 `storyboard.py`(`duration()` 포함), `job-results.schema.json`, `editing-worker-contract.md`, 작업자 `compose.py`의 `Storyboard`에 함께 넣는다. `music`의 `calm`은 계약에 남긴다.
- 검증: `test_storyboard.py`(새 하한, `hook_seconds` 기본·범위, 옛 구성표 통과), `test_contracts.py`(키 일치), `test_compose_contract.py`. 지표 재기는 없다(동작 변화 없음).
- 배포: 이 단계의 백엔드를 먼저 운영에 올리고 반영을 확인한 뒤 다음 단계 작업자를 올린다(설계 10장).

## 3단계: 훅 읽기와 음성 맞춤 길이 (작업자)
- 할 일
  - `tts/fit.py`: 음성에 맞춰 늘리고 줄이기(1-1단계의 `PAD` 0.2·`VOICE_DELAY` 0.1 위에서), 훅 `hook_seconds` 채우기, 박자 길이를 받으면 박자로 올림(이 단계는 박자 없이 0.1초 올림).
  - `render/promo.py`: `narration_plan`에 훅 문장, 첫 장면 문구·음성을 훅 뒤로, `_lengths`·`total_seconds`가 `hook_seconds`를 쓴다.
  - ~~`tts/voice.py`: `SPEED` 1.15(설계 Q1 (a)일 때).~~ 결정(2026-12-15, 사용자): 1.05 그대로(1.15는 `line_match` 3/5, 설계 Q1).
- 검증
  - 단위: 가짜 TTS로 공백 = `seconds - 음성` ≤ `PAD + 0.1`, 훅 음성 0.1초 시작, 첫 장면 문구 시각 = `hook_seconds`, 모델 없음이면 Claude `seconds` 그대로.
  - 지표: 서비스 고정 입력 5편으로 `hook_voiced`, `max_gap`, `sync_offset`, `line_match` 통과율. (프롬프트를 아직 안 바꿔 `total_seconds`는 볼 수만 있다.)
- 결과(2026-12-15, 2단계 전에 계약 변경 없이, `docs/review-verification/promo-curiosity.md`): 줄이기·훅 길이는 렌더 때만 맞추고 compose는 늘리기만 유지했다. 서비스 고정 입력 5편(compose 로컬 LLM)에서 `hook_voiced` 5/5, `max_gap` 0.22~0.54(5/5), `line_match` 5/5, `sync_offset` 0/5. `sync_offset` 실패는 문장 사이 무음이 검사 도구 `SNAP`(0.3초)보다 짧아져 `refine`이 앞 문장 시작을 잡기 때문이다(따로 잰 말 시작은 자막 뒤 0.07~0.28초). `SPEED` 1.15는 같은 구성표에서 `line_match` 3/5라 하지 않았다(사용자가 1.05로 확정). 이어서 사용자 승인으로 `refine`을 고쳐(앞 문장과 이어진 음성 구간이면 받아쓴 단어 시각) 같은 5편을 다시 재니 `sync_offset` 4/5(0.12~0.2, 1편 0.42)로 아직 5/5가 아니다. 남은 1편은 VAD가 문장 5개를 한 구간으로 합치고 whisper가 단어를 앞 단어 끝에 붙여 말 시작을 잴 수 없는 경우다. 이어서 사용자 승인으로 음성만 트랙(`--voice`)을 재게 하고 같은 구성표 5편을 다시 렌더해 재니 `sync_offset`은 여전히 4/5(1편 0.42)다. 음성 트랙에서는 VAD가 문장마다 구간을 하나씩 정확히 나누는데(5편 모두 문장 6개·구간 6개, 순서대로 맞추면 0.07~0.14초), `refine`의 "닿는 구간이 여럿이면 단어 시각" 규칙이 앞 문장 구간을 함께 잡아 whisper 단어 시각(0.42초 이름)으로 바꾸기 때문이다. 이어서 사용자 승인(2026-12-16)으로 `refine`을 "앞 문장과 합쳐진 구간일 때만 단어 시각, 아니면 앞 문장 끝 뒤 첫 구간"으로 바꾸자 C 묶음 5편(음성 트랙)이 `hook_voiced`·`max_gap`·`sync_offset`(0.128~0.136)·`line_match` 모두 5/5로 **3단계 통과**. 섞인 소리로만 잴 수 있는 B 묶음은 `sync_offset` 4/5(B4 0.42, VAD가 음악 때문에 문장 5개를 합치고 whisper가 단어를 앞 단어 끝에 붙임).

## 4단계: 프롬프트와 끝 카드 CTA (작업자)
- 할 일: `COMPOSE_SYSTEM`을 설계 4.3대로(훅 8~16자 질문·반전, 장면 문장 8~22자 구체적 볼거리, 기호 금지, 장면 3~5개 14~20초, `bright`·`upbeat`만, 검색 CTA, 좋은 예·나쁜 예). `_check`: 기호 검사, `calm` 거부, 맞춘 길이 20초 초과 시 한 번 다시 묻기(설계 Q3에 따라 실패 또는 30초 안 받아들이기). `compose_storyboard`에 `max_seconds` 선택 인자.
- 검증
  - 단위: 가짜 claude로 기호·`calm`·20초 초과 다시 묻기, `max_seconds` 반영.
  - 지표: 서비스 5편 `total_seconds` 포함 1~6번 지표(`cta_brand`·`cut_beat_offset` 빼고) 통과율.
  - 사람: 5편의 문장을 읽고 사진·프롬프트에 없는 사실(가격·효능·순위·인기)이 없는지 본다(기존 사람 눈 확인 그대로).

## 5단계: 빠른 곡·박자 컷·하드 컷·효과음 (작업자)
- 사전 조건(사람): 설계 Q2 새 곡 선택, 곡 페이지 CC0 확인, `worker/assets/music/LICENSES.txt`에 기록, 받기 승인.
- 할 일
  - `worker/scripts/fetch_music.sh`·`LICENSES.txt`에 새 곡(sha256·BPM·첫 강박). `render/music.py` `_TRACKS`에 BPM·첫 강박 시작 초·제목·작가, `calm` → `upbeat` 곡으로 바꿔 쓰기.
  - `fit_storyboard`가 곡 BPM으로 박자 올림(`compose` 처리기·`promo_render`·devlog가 곡 BPM을 넘긴다).
  - `build_promo_command`: `xfade` → `concat` 하드 컷, 컷마다 합성 "휙"(설계 5.4 A), 음악 쪽에 섞기.
- 검증
  - 단위: 박자 올림 경계가 `k × 60/BPM`, `concat` 길이 = 구성표 합 ±0.1초, 명령에 효과음 입력(`anoisesrc`)이 컷 수만큼.
  - 지표: 서비스 5편 전 지표(`cta_brand` 빼고) 통과율. `cut_beat_offset`이 떨어지면 곡 `시작 초`(첫 강박)를 먼저 다시 잰다.
  - 사람: 한 편을 들어 효과음 크기·음악 크기(`MUSIC_UNDER_VOICE`)를 정한다.

## 6단계: devlog 재료 → 결과 공개 (devlog, worker 선택 인자 둘)
- 할 일
  - worker: 렌더에 훅 구간 배경 화면 선택 인자(`hook_frame`), 결과 공개 컷의 "쿵" 효과음 선택.
  - devlog: 재료 격자 PNG + 요청 한 줄, `hook_title` 바꾸기("이 사진 N장으로 광고가 될까?"), 끝 카드 "사진 N장과 한 줄로 이 광고" / "CutPick 검색해 보세요" + 작은 "프로필 링크 · @계정", `END_CTA`·made-by 표시 삭제, `max_seconds`, 캡션 둘째 단락, 크레딧을 worker 곡 목록에서 읽기. "가상 상품 · AI 예시" 표시와 `DISCLOSURE`는 그대로.
- 검증
  - 단위(`devlog/tests/test_promoreel.py`): 재료 화면이 훅 구간에 쓰인다, 끝 카드 문장, 표시가 영상 내내, 캡션 첫 줄 `DISCLOSURE`, 해시태그.
  - 지표: devlog 고정 입력 5편 전 지표(`cta_brand` 포함) 통과율.
  - 사람: 한 편의 재료 화면 프레임에서 격자·요청 한 줄·훅 띠가 겹치지 않는지, 가상 표시가 보이는지.

## 7단계: 결과 화면 안내 한 줄 (frontend, 설계 Q8 (a)일 때만)
- 할 일: `ResultScreen.tsx` 훅 고치기 칸 아래 안내 한 줄.
- 검증: `npm run typecheck`(check.sh), `frontend-dev` 스킬로 화면을 띄워 눈으로 확인. 고친 훅으로 다시 만든 한 편을 지표로 잰다(`hook_voiced`, `max_gap`).

## 8단계: 마무리 확인
- 서비스·devlog 각각 5편 최종 지표를 다시 재 검증 기록에 남긴다.
- 사용자가 각 종류 2편 이상을 보고 "궁금해서 끝까지 보게 되는지"를 판정한다(지표가 재지 못하는 부분). 아쉬우면 설계 Q1 (b)(다른 목소리)와 Q5 (b)(훅 변형)를 다음 후보로 둔다.
- 배포: 백엔드(2단계)는 이미 운영. 작업자·devlog는 `scripts/deploy.sh`로, 반영 확인은 `deploy-check` 스킬. 운영 작업자 시작 로그에서 모델·곡을 찾는지 본다.

## 되돌리기
설계 11장. 작업자·devlog 단계는 각각 되돌리기 커밋, 백엔드 계약(넓히기)은 되돌리지 않는다.
