# 사진 홍보 영상 AI 음성 확인 기록

허브: [루트 CLAUDE.md](../../CLAUDE.md)

> 작성일: 2026-12-10 · 대상: 홍보 영상에 AI 음성과 음악 자동 줄이기 · 설계: `docs/design/promo-narration.md` · 계획: `docs/plans/promo-narration.md` · 커밋 범위: `46ed91b..` 최종 수정 커밋(`fix(worker): AI 음성의 BMP 밖 문자와 캐시 상한, 대본 길이 지시`)
> 이 문서에는 실제로 실행한 것과 그 결과만 적었다. 하지 않은 것은 4장에 따로 적었다.

## 1. 자동 검사
- 마지막에 `./scripts/check.sh` 전체를 돌려 통과했다: 백엔드 583 passed(경고 1개, 기존 `StarletteDeprecationWarning`), 작업자 319 passed 2 skipped, 하네스 57 passed, 프론트 타입 검사 통과.
- 작업 1(길이 전달 테스트)에서는 RED를 먼저 확인했다. `_record_render`에서 duration 전달을 뺀 채 `tests/pure/editing/test_photo_use_cases.py`를 돌리면 `assert 16.0 == 18.4`로 실패했고, 되돌린 뒤 통과했다.
- 작업 3(`tts.fit`)도 RED로 시작했다. `tests/test_tts_fit.py` 수집 시 `ModuleNotFoundError: tts.fit`였고, 구현 뒤 `tests/test_tts_fit.py`와 `tests/test_compose.py` 33 passed.
- 작업 4(렌더)는 `tests/test_promo_render.py`가 20 passed였다. 이어서 60초를 넘는 음성은 빼고 만드는 수정(`3c15aca`)을 하고 다시 검토를 받았다.
- 작업 5(약관)는 프론트 타입 검사를 통과했다.
- 시험 환경에 `onnxruntime`이 없으면 음성 실제 동작 테스트는 건너뛴다(작업자 2 skipped 중 해당).
- 사용자 승인 뒤(2026-12-10) 작업자 가상환경에 `onnxruntime==1.32.0`을 설치하고 `worker/scripts/fetch_tts.sh`로 모델 7개를 받았다(sha256 모두 확인, 409MB). 그 뒤 `tests/test_tts_voice.py` 2 passed(실제 모델 테스트 포함), `./scripts/check.sh` 종료 코드 0: 백엔드 583 passed(경고 1개), 작업자 320 passed 1 skipped, 하네스 57 passed, 프론트 타입 통과.
- 최종 검토 수정(BMP 밖 문자): "🆕 신메뉴 출시"가 `OverflowError`로 터지는 것을 실제 모델 테스트로 먼저 확인(RED)했다. `tts.voice`에서 `ord > 0xFFFF` 문자를 지운 뒤 `tests/test_tts_voice.py` 7 passed(실제 모델 포함). 지운 결과가 비면 0.1초 무음으로 다룬다(0초 wav는 ffmpeg가 멈춰서 `seconds`와 `synth`가 같은 0.1초).
- 최종 검토 수정(캐시 상한): 문장 캐시를 최대 64개 LRU로 바꿨고, 65번째 문장에서 가장 오래 안 쓴 것이 빠지는 것을 가짜 엔진 테스트로 확인했다. 수정 뒤 `./scripts/check.sh` 통과: 백엔드 583 passed, 작업자 325 passed 1 skipped, 하네스 57 passed, 프론트 타입 통과.

## 2. 실제 모델로 확인한 것
컨트롤러가 시험용 가상환경(`onnxruntime` 1.32.0)과 시험 모델 사본을 빌려 직접 돌렸다. 이때는 작업자 가상환경에 아직 설치하기 전이었다.

| 항목 | 본 것 | 결과 |
| --- | --- | --- |
| `tts.voice` 실제 동작 | 문구 "CutPick으로 9:16 숏폼을 3분 만에" | `seconds` 3.802 = wav 3.802초, 모노 16비트, `load_voice`는 같은 객체를 돌려줌 |
| 음성 렌더 한 편 | 사진 3장, 장면 문구 3개 + 끝 카드 | 맞춘 장면 [3.4, 5.7, 4.3]초, 끝 카드 3.0초, 전체 17.9초, 통합 음량 −16.2 LUFS |
| 프레임 | 렌더 결과에서 프레임을 봄 | "AI 음성" 표시가 보이고 자막·훅 띠와 겹치지 않음 |

결과 파일은 `worker/out/promo-narration-real/promo.mp4`(git 무시).

## 3. 검토에서 나온 판단(기록)
- 렌더에서 맞춘 길이가 60초를 넘으면 음성 없이 렌더하고 경고를 남긴다(백엔드가 60초 초과 duration을 거부하므로).
- "AI 음성" 표시는 설계의 "구석"이 아니라 y 660 오른쪽에 둔다(훅 띠와 인스타 상단 UI를 피함). 값은 `AI_BADGE_TOP` 하나다.
- 이용 약관은 라이선스 부록 A 금지 항목 13개를 모두 옮겼다(처음에는 (a)~(j)만 열거한 계획 결함이 있었고 `b56976d`에서 고쳤다).
- 사소하게 남긴 것: Voice 캐시 상한 없음, 빈 문장 처리 없음, 정확히 60초 경계 테스트 없음, 렌더 테스트가 음성 신호·LUFS를 직접 단정하지 않음.

## 4. 하지 않은 것
- 운영 배포와 운영 작업자 재시작.
- 운영에서 사진 3장으로 만들어 사람이 직접 듣기.
- 이용 약관 화면의 브라우저 눈 확인(타입 검사와 코드 검토만 했다).
- 사용자의 음질, 음악 대비 음성 비율, "AI 음성" 표시 위치 판단.
