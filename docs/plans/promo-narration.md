# 사진 홍보 영상 AI 음성 안내 구현 계획

허브: [루트 CLAUDE.md](../../CLAUDE.md)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 사진 홍보 영상의 장면 문구를 Supertonic F1 목소리로 읽어 주고, 배경음악은 말하는 동안 줄이며, 자막은 같은 문장을 음성에 맞춰 띄운다.

**Architecture:** 작업자에 `worker/tts/`(Supertonic 실행 + 구성표 길이 맞추기)를 더한다. `compose`는 Claude 응답을 검증한 뒤 음성 길이에 맞춰 장면 길이를 늘리고, `promo_render`는 렌더 직전에 다시 맞춘 뒤 장면 음성을 만들어 FFmpeg로 섞는다. 백엔드는 늘어난 상한과 `end_card.seconds`, 렌더 결과의 실제 길이 `duration`을 받는다.

**Tech Stack:** Python·onnxruntime·FFmpeg·Pillow(작업자), FastAPI·pydantic(백엔드), Next.js(화면)

**Spec:** `docs/design/promo-narration.md`(승인 2026-12-10), 바탕 `docs/design/promo-video.md`, 계약 `docs/spec/editing-worker-contract.md`

## Global Constraints
- 목소리 `F1`, 단계 수 8, 빠르기 1.05, 언어 `ko`. 비용 0원(유료 TTS 금지).
- 구성표 새 상한: 장면 `caption` 0~60자, 장면 `seconds` 2~8, `end_card.seconds` 2.5~5(없으면 2.5). 전체 15~30초 = 장면 `seconds` 합 + 훅 1.5 + `end_card.seconds`. 나머지 규칙은 그대로.
- 길이 맞추기: 장면 `seconds` ≥ 음성 길이 + 0.6, `end_card.seconds` ≥ 끝 카드 음성 + 0.5(아니면 늘린다, 0.1초 단위 올림). 음성은 문구가 뜬 뒤 0.2초에 시작한다. 첫 장면 문구·음성은 0초(음성 0.2초)에 시작하고 문구는 늘 아래(`SUB_CENTER`).
- 끝 카드 읽는 문장: `cta`가 있으면 `f"{title}, {cta}"`, 없으면 `title`.
- 영상 내내 오른쪽 위에 "AI 음성" 표시(음성이 들어간 영상만). 전체 소리 −16 LUFS, 배경음악은 음성을 기준으로 `sidechaincompress`로 줄인다.
- 모델 없으면(파일 없음) 실패시키지 않는다: `compose`는 Claude의 `seconds` 그대로, `promo_render`는 음성·표시 없이 지금처럼 렌더하고 경고 로그.
- 모델 위치 `worker/assets/models/supertonic/`(git 무시), 출처 `huggingface.co/supertone-oss-archive/supertonic-3`. 가져올 코드 `github.com/supertone-inc/supertonic` 커밋 `1e9799e964ea4c0dad7cde993b65c3c813a7b373`의 `py/helper.py`(MIT).
- 같은 구성표 규칙을 백엔드 `storyboard.py`, `docs/spec/job-results.schema.json`, 작업자 `worker/llm/compose.py` 세 곳에서 맞춘다. 문서 링크 규칙(허브 링크 1개, 다른 문서는 백틱). 작업마다 `scripts/check.sh`.
- 설치(`onnxruntime`)와 모델 받기는 사용자 승인 뒤에만 한다. 운영 컨테이너·운영 작업자는 직접 멈추거나 켜지 않는다.

## Review Focus
1. 운영에 이미 있는 옛 구성표(`end_card.seconds` 없음, 문구 30자 이하)로 훅 문구를 고쳐 다시 만들기 → 백엔드가 받아들이고, 작업자는 끝 카드 2.5초로 읽고 길이를 맞춰 렌더한다. Task 1·4 테스트.
2. 문구가 빈 장면 → 그 장면은 음성·자막 없이 음악만, 다른 장면 음성 시작 시각은 밀리지 않는다. Task 4 테스트.
3. 모델이 없는 작업자 → `compose`·`promo_render` 둘 다 성공하고 경고를 남기며, 영상에 "AI 음성" 표시가 없다. Task 3·4 테스트.
4. 숫자·영어가 섞인 문장("CutPick", "9:16", "3분") → 음성 만들기가 터지지 않는다. Task 2 실제 모델 테스트(모델 없으면 건너뜀).
5. 다시 만들 때 맞춘 길이가 30초를 넘는 경우 → 렌더는 그대로 성공하고 `duration`을 보고하며 백엔드가 받는다(상한 60초). Task 1·4 테스트.

---

### Task 1: 계약과 백엔드

**Files:**
- Modify: `backend/apps/editing/app/dtos/storyboard.py`(`Scene.caption` max 60, `Scene.seconds` le 8, `EndCardText.seconds: float = 2.5` ge 2.5 le 5, `duration()`이 `end_card.seconds`를 쓴다. `END_CARD_SECONDS` 상수는 기본값으로만 남긴다)
- Modify: `backend/apps/editing/app/dtos/job_results.py`(`OutputResult.duration: float | None = None`, gt 0 le 60)
- Modify: `backend/apps/editing/domain/entities/project.py`(`record_render(outputs, now, durations: Mapping[str, float] | None = None)` — 있으면 그 숏폼의 `end`를 `start + duration`으로 바꾼다)
- Modify: `backend/apps/editing/app/use_cases/worker_use_cases.py`(`_record_render`가 `duration`을 모아 넘긴다)
- Modify: `docs/spec/job-results.schema.json`(`scene.caption` maxLength 60, `scene.seconds` maximum 8, `end_card_text.seconds` 선택 2.5~5, `output.duration` 선택), `docs/spec/editing-worker-contract.md`(같은 내용 + `duration` 설명)
- Test: `backend/tests/pure/editing/test_storyboard.py`, `backend/tests/pure/editing/test_contracts.py`(기존 키 비교가 통과해야 한다), 렌더 기록 테스트가 있는 기존 파일(`grep -rn "record_render" backend/tests`)

**Interfaces:**
- Produces: 렌더 결과 `{"outputs": [{"short_id": "promo-1", "output_name": "shorts/promo-1.mp4", "duration": 18.4}]}`를 받는 백엔드. 구성표 `end_card` 안 선택 키 `seconds`.

- [ ] **Step 1: 실패하는 테스트 쓰기**
  - `test_caption_up_to_60_chars_and_scene_up_to_8_seconds`: 60자 문구·8초 장면 통과, 61자·8.1초는 `ValidationError`.
  - `test_end_card_seconds_defaults_and_counts_in_duration`: `end_card`에 `seconds`가 없으면 2.5, 장면 합 12 + 훅 1.5 + `seconds` 4.0 → `duration()` 17.5. 2.4와 5.1은 거부.
  - `test_old_storyboard_without_end_card_seconds_is_valid`: 운영 옛 구성표 모양(문구 30자 이하, `end_card`에 `title`·`cta`만) 통과.
  - `test_record_render_updates_end_from_duration`: `promo-1`(start 0, end 16)에 `durations={"promo-1": 18.4}` → `end` 18.4, 상태 done. `durations` 없으면 `end` 그대로.
  - `test_render_result_duration_bounds`: `duration` 0, 60.1은 거부, 18.4 통과, 없어도 통과.
- [ ] **Step 2: 실행해 실패 확인** — Run: `cd backend && .venv/bin/pytest tests/pure/editing -q -k "storyboard or render or contract"` / Expected: 새 테스트 FAIL
- [ ] **Step 3: 위 Files대로 구현.** 스키마 JSON과 pydantic 키가 같아야 `test_contracts.py`가 통과한다.
- [ ] **Step 4: 실행해 통과 확인** — Run: `./scripts/check.sh` / Expected: 모두 통과
- [ ] **Step 5: 커밋** — `feat(editing): 홍보 영상 음성용 구성표 상한과 렌더 길이 보고`

### Task 2: 작업자 음성 모듈

**Files:**
- Create: `worker/tts/__init__.py`, `worker/tts/supertonic.py`(위 커밋의 `py/helper.py`를 가져온 것. 머리에 MIT 고지 원문과 "CutPick에서 바꿈: …" 줄. 바꾸는 것은 import 정리 정도로 최소화), `worker/tts/MODEL_LICENSE.txt`(Open RAIL-M 전문, `/private/tmp/claude-501/-Users-ryujun-Documents-short-form/60b79321-e64d-43d8-a683-eba413c9a2a1/scratchpad/supertonic-license.txt`를 그대로 복사)
- Create: `worker/tts/voice.py`
- Create: `worker/scripts/fetch_tts.sh`(아래 7개 파일을 `.part`로 받아 sha256 확인 뒤 옮긴다. 기존 `worker/scripts/fetch_music.sh` 방식)
- Modify: `worker/requirements.txt`(`onnxruntime==1.32.0`), `worker/CLAUDE.md` 실제 파일 `docs/worker-CLAUDE.md`(폴더 목록에 `tts/` 한 줄)
- Test: `worker/tests/test_tts_voice.py`

받을 파일과 sha256(경로는 `https://huggingface.co/supertone-oss-archive/supertonic-3/resolve/main/<경로>`):

| 경로 | sha256 |
| --- | --- |
| `onnx/duration_predictor.onnx` | `c3eb91414d5ff8a7a239b7fe9e34e7e2bf8a8140d8375ffb14718b1c639325db` |
| `onnx/text_encoder.onnx` | `c7befd5ea8c3119769e8a6c1486c4edc6a3bc8365c67621c881bbb774b9902ff` |
| `onnx/tts.json` | `42078d3aef1cd43ab43021f3c54f47d2d75ceb4e75f627f118890128b06a0d09` |
| `onnx/unicode_indexer.json` | `9bf7346e43883a81f8645c81224f786d43c5b57f3641f6e7671a7d6c493cb24f` |
| `onnx/vector_estimator.onnx` | `883ac868ea0275ef0e991524dc64f16b3c0376efd7c320af6b53f5b780d7c61c` |
| `onnx/vocoder.onnx` | `085de76dd8e8d5836d6ca66826601f615939218f90e519f70ee8a36ed2a4c4ba` |
| `voice_styles/F1.json` | `bbdec6ee00231c2c742ad05483df5334cab3b52fda3ba38e6a07059c4563dbc2` |

**Interfaces:**
- Produces (`worker/tts/voice.py`):
  - `MODEL_DIR: Path`(= `worker/assets/models/supertonic`)
  - `class Voice`: `seconds(text: str) -> float`(음성 길이, 같은 문장은 한 번만 계산하도록 캐시), `synth(text: str, dest: Path) -> Path`(모노 16비트 wav를 `wave` 표준 모듈로 쓴다)
  - `load_voice(model_dir: Path = MODEL_DIR) -> Voice | None`: 7개 파일 중 하나라도 없으면 `None`. 있으면 한 번만 읽어 둔다(같은 `model_dir`이면 같은 객체).

- [ ] **Step 1: 실패하는 테스트 쓰기**
  - `test_load_voice_returns_none_without_model(tmp_path)`: 빈 폴더 → `None`.
  - `test_real_voice_reads_mixed_text`(모델 없으면 `pytest.skip`): "CutPick으로 9:16 숏폼을 3분 만에" → `seconds()` 1~8초, `synth()` 결과 wav가 열리고 길이가 `seconds()`와 ±0.05초.
- [ ] **Step 2: 실행해 실패 확인** — Run: `cd worker && .venv/bin/pytest tests/test_tts_voice.py -q` / Expected: FAIL(모듈 없음)
- [ ] **Step 3: 구현.** `onnxruntime` import는 `load_voice` 안에서 한다(모델 없으면 import도 안 한다).
- [ ] **Step 4: 통과 확인** — Run: `./scripts/check.sh` / Expected: 통과(실제 모델 테스트는 모델이 있으면 PASS, 없으면 SKIP)
- [ ] **Step 5: 커밋** — `feat(worker): Supertonic 음성 모듈과 모델 받기 스크립트`

### Task 3: 길이 맞추기와 compose

**Files:**
- Create: `worker/tts/fit.py`
- Modify: `worker/llm/compose.py`(상한을 Task 1과 같게: `caption` 60, `seconds` le 8, `EndCardText.seconds` 2.5~5 기본 2.5, 전체 길이 검사에 `end_card.seconds`. `compose_storyboard(prompt, photos, *, run=..., voice_seconds: Callable[[str], float] | None = None)`. `_check`가 검증 → `voice_seconds`가 있으면 `fit_storyboard` → 다시 `Storyboard` 검증과 전체 길이 검사. 어기면 `LlmOutputError`라 `_ask`가 한 번 다시 묻는다)
- Modify: `COMPOSE_SYSTEM` 지시: `caption`은 "그 장면에서 성우가 읽을 한 문장, 60자 이하, 장면 seconds 1초에 4.5글자를 넘지 않게. 홍보 말투(질문으로 시작하거나 짧게 끊기), 사실은 사진·프롬프트에 있는 것만. 첫 장면 문장이 훅 역할". `seconds`는 2~8초. `end_card.title`과 `cta`는 이어서 읽히니 합쳐 25자 안팎. 형식 예시에 `"seconds": 2.5`를 넣은 `end_card`.
- Modify: `worker/runner/handlers/compose.py`(`load_voice()`가 `None`이면 경고 로그 "음성 모델이 없어 장면 길이를 맞추지 않는다", 있으면 `voice.seconds`를 넘긴다. 테스트에서 바꿔 끼울 수 있게 키워드 인자 `voice_loader=load_voice`)
- Test: `worker/tests/test_tts_fit.py`, `worker/tests/test_compose.py`

**Interfaces:**
- Consumes: Task 2 `load_voice`, `Voice.seconds`.
- Produces (`worker/tts/fit.py`):
  - 상수 `VOICE_DELAY = 0.2`, `SCENE_PAD = 0.6`, `END_PAD = 0.5`, `END_CARD_DEFAULT = 2.5`
  - `end_card_line(card: dict) -> str`
  - `fit_storyboard(storyboard: dict, seconds: Callable[[str], float]) -> dict`: 새 dict를 돌려준다(입력은 바꾸지 않는다). 빈 문구 장면은 그대로. `end_card["seconds"]`는 항상 채운다(없던 옛 구성표면 2.5에서 출발). 상한은 보지 않는다(검사는 부르는 쪽).

- [ ] **Step 1: 실패하는 테스트 쓰기** (가짜 길이 `lambda t: len(t) / 4.5`)
  - `test_fit_extends_short_scene`: 문구 18자(4.0초) 장면 `seconds` 3 → 4.6. 이미 6이면 6 그대로.
  - `test_fit_skips_empty_caption`: 빈 문구 장면 `seconds` 그대로.
  - `test_fit_end_card`: `title` "컷픽", `cta` "지금 확인해 보세요" → 읽는 문장 "컷픽, 지금 확인해 보세요", `seconds`는 max(2.5, 길이+0.5)를 0.1 올림. `cta`가 비면 "컷픽"만.
  - `test_fit_old_storyboard_gets_end_seconds`: `end_card.seconds` 없는 입력 → 결과에 2.5 이상 값, 입력 dict는 그대로.
  - `test_compose_fits_lengths_with_voice`(가짜 claude 실행기): 응답 장면 `seconds` 2인데 문구가 길면 결과 `seconds`가 늘어 있다.
  - `test_compose_reasks_when_fit_exceeds_30s`: 첫 응답은 맞춘 뒤 30초를 넘고 두 번째 응답은 맞는다 → 두 번째 결과, 실행기 호출 2회.
  - `test_compose_without_voice_keeps_seconds`: `voice_seconds=None` → Claude `seconds` 그대로.
  - `test_handle_compose_warns_without_model`(caplog): `voice_loader=lambda: None` → 성공, 경고 로그.
- [ ] **Step 2: 실패 확인** — Run: `cd worker && .venv/bin/pytest tests/test_tts_fit.py tests/test_compose.py -q` / Expected: FAIL
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인** — Run: `./scripts/check.sh` / Expected: 통과
- [ ] **Step 5: 커밋** — `feat(worker): 음성 길이에 맞춰 장면 길이를 늘리는 compose`

### Task 4: 음성을 넣은 렌더

**Files:**
- Modify: `worker/render/overlays.py`(`ai_voice_badge_png(dest: Path) -> Path`: 오른쪽 위 작은 "AI 음성" 글자, 반투명 어두운 둥근 바탕. 자리는 훅 띠·인스타 상단 UI와 겹치지 않게 정하고 프레임으로 확인)
- Modify: `worker/render/promo.py`
  - `_lengths`, 끝 카드 구간이 `end_card.get("seconds", 2.5)`를 쓴다.
  - `narration_plan(storyboard: dict) -> list[tuple[str, float, float, float]]`: 읽을 문장마다 `(text, caption_start, voice_start, slot_end)`. 첫 장면 `caption_start` 0, 나머지 장면은 장면 시작(`1.5 + 앞 장면 seconds 합`), 끝 카드는 끝 카드 시작. `voice_start = caption_start + 0.2`. `slot_end`는 그 장면(첫 장면은 1.5 + seconds) 또는 끝 카드 끝. 빈 문구 장면은 빠진다.
  - `promo_overlays(storyboard, work, voice_seconds: Callable[[str], float] | None = None)`: 음성이 있으면 장면 문구를 `chunk_sentence(text, voice_start, voice_start + 길이, None)` 조각으로 나눠 조각마다 PNG를 띄우고, 마지막 조각은 `slot_end`까지 늘린다. 첫 장면 문구는 `SUB_CENTER`. 음성이 있으면 "AI 음성" 표시를 0~끝까지. 음성이 없으면 지금 동작 그대로(첫 장면 문구 시작만 0초로 바뀐다).
  - `build_promo_command(storyboard, frames, overlays, music, out, narration: list[tuple[Path, float]] = ())`: `narration`은 `(wav, voice_start)`. 음성이 있으면 `adelay`로 놓고 `amix`(normalize=0)로 모은 뒤, 배경음악이 있으면 음성을 키로 `sidechaincompress`(시험본 값 threshold 0.03, ratio 8, attack 20, release 400에서 출발) 후 음성과 섞는다. 마지막에 `loudnorm=I=-16:TP=-1.5`. 음악 없이 음성만이면 음성을 전체 길이로 채워 `loudnorm`. 둘 다 없으면 지금처럼 무음 트랙.
- Modify: `worker/runner/handlers/promo_render.py`: `voice_loader=load_voice` 키워드. 음성이 있으면 `fit_storyboard`로 맞추고, `narration_plan`의 문장마다 `synth`로 wav를 만든다. 없으면 경고. 결과 `outputs[0]["duration"]` = 맞춘 구성표의 전체 길이(소수 첫째 자리 반올림).
- Test: `worker/tests/test_promo_render.py`

**Interfaces:**
- Consumes: Task 2 `load_voice`/`Voice`, Task 3 `fit_storyboard`, `end_card_line`, `VOICE_DELAY`.
- Produces: 렌더 결과에 `duration`(Task 1 백엔드가 받는다).

- [ ] **Step 1: 실패하는 테스트 쓰기** (가짜 음성: `seconds`는 글자 수/4.5, `synth`는 그 길이의 1kHz 사인파 wav)
  - `test_narration_plan_times`: 장면 3개(문구 있음, 빈 문구, 있음) + 끝 카드 → 문장 3개, 첫 문장 `voice_start` 0.2, 셋째 문장 `caption_start` = 1.5 + 장면1·2 seconds, 끝 카드 문장 "이름, 행동 유도".
  - `test_first_scene_caption_at_bottom_from_zero`: 첫 장면 `caption_at` "top"이어도 첫 문구 PNG 구간이 0에서 시작하고 아래 자리.
  - `test_overlays_have_ai_badge_only_with_voice`.
  - `test_command_mixes_narration_with_ducking`: 명령 문자열에 `adelay`, `sidechaincompress`, `loudnorm=I=-16`.
  - `test_render_with_fake_voice`(실제 FFmpeg): 1080×1920, 오디오 있음, 길이 = 맞춘 구성표 합 ±0.2초, 결과 `duration`이 같은 값.
  - `test_render_old_storyboard_long_after_fit`: `end_card.seconds` 없는 옛 구성표 + 긴 문장으로 30초를 넘김 → 성공, `duration` > 30.
  - `test_render_without_model_has_no_voice`(caplog): `voice_loader=lambda: None` → 성공, 경고, 결과에 `duration`은 구성표 길이.
- [ ] **Step 2: 실패 확인** — Run: `cd worker && .venv/bin/pytest tests/test_promo_render.py -q` / Expected: FAIL
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인** — Run: `./scripts/check.sh` / Expected: 통과
- [ ] **Step 5: 프레임 확인** — 가짜 음성 렌더에서 1초·중간·끝 프레임을 PNG로 뽑아 "AI 음성" 표시가 훅 띠·자막과 겹치지 않는지 본다. 보고서에 프레임 경로를 적는다.
- [ ] **Step 6: 커밋** — `feat(worker): 홍보 영상에 AI 음성과 음악 자동 줄이기`

### Task 5: 이용 약관과 동의 한 줄

**Files:**
- Create: `frontend/app/terms/page.tsx`, `frontend/components/screens/TermsScreen.tsx`(기존 화면 컴포넌트의 머리·여백 스타일을 따른다)
- Modify: `frontend/components/screens/PhotoPromoScreen.tsx`(만들기 버튼 아래 한 줄: "만들기를 누르면 [이용 약관]에 동의합니다. 영상에는 AI 음성이 들어갑니다." `[이용 약관]`은 `/terms`로 가는 `next/link`, 새 탭 아님)
- 약관 내용(한국어, 짧게): 제목 "CutPick 이용 약관", 1) 서비스 설명 한 줄, 2) AI 음성 안내: 사진 홍보 영상의 음성은 Supertone의 Supertonic 모델(Open RAIL-M)로 만든 AI 음성이며 영상에 "AI 음성" 표시가 들어간다, 이 표시를 지우거나 사람 목소리로 속이지 않는다. 3) 금지: 법을 어기는 목적, 미성년자를 해치는 것, 남을 해칠 목적의 허위 정보, 남을 해칠 수 있는 개인정보, 기계가 만든 것을 밝히지 않고 퍼뜨리는 것, 명예훼손·비방·괴롭힘, 동의 없이 남을 흉내 내는 것, 사람의 권리에 불리한 완전 자동 결정, 차별, 약점을 이용해 행동을 왜곡하는 것(라이선스 부록 A를 옮긴 것). 4) 어기면 이용을 막을 수 있다. 5) 시행일 2026-12-10.

- [ ] **Step 1: 구현**
- [ ] **Step 2: 확인** — Run: `./scripts/check.sh` / Expected: 프론트 타입 검사 포함 통과
- [ ] **Step 3: 커밋** — `feat(frontend): 이용 약관 화면과 사진 홍보 동의 한 줄`

### Task 6: 문서 마무리

**Files:**
- Modify: `docs/design/promo-video.md`("하지 않는 것"의 음성 줄에 "→ `docs/design/promo-narration.md`에서 더함")
- Create: `docs/review-verification/promo-narration.md`(실제로 실행한 확인과 결과만: 테스트 수, 프레임 확인 경로, 실제 모델 렌더를 했으면 그 결과)

- [ ] **Step 1: 쓰기** — 실행하지 않은 확인은 "하지 않음"으로 적는다.
- [ ] **Step 2: 확인** — Run: `./scripts/check.sh` / Expected: 통과
- [ ] **Step 3: 커밋** — `docs: 홍보 영상 AI 음성 확인 기록`

## 출시(계획 밖, 사람과 함께)
1. 사용자 승인 뒤 로컬 작업자에 `onnxruntime` 설치, `worker/scripts/fetch_tts.sh` 실행.
2. main 푸시 → CI·이미지 → 운영 백엔드 반영 확인(`deploy-check`).
3. 사용자가 운영 작업자를 다시 켠다. 시작 로그에 모델 경고가 없어야 한다.
4. 운영에서 사진 3장으로 한 편 만들어 사용자가 듣는다.
