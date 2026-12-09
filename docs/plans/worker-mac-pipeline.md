# 맥북 파이프라인 구현 계획

허브: [루트 CLAUDE.md](../../CLAUDE.md)

> 실행 방법: 서브에이전트가 작업(Task) 하나씩 구현하고, 다른 검토자가 확인한 뒤 다음 작업으로 넘어간다(superpowers:subagent-driven-development). 단계는 체크박스(`- [ ]`)로 표시한다. 커밋마다 `scripts/check.sh`를 통과시키고 main에 푸시한다(설계 7.1).

**목표:** 말하는 영상 하나가 맥북 작업자에서 preprocess → analyze → (자막 검토) → plan → render를 거쳐 홍보용 9:16 숏츠 2~5개가 된다.

**방식:** 처리기는 모두 `worker/runner/handlers/`에 둔다. 파일 주고받기는 공용 입출력 함수 하나로 모아, 같은 처리기가 API 연결(작업자)과 로컬 한 파일 명령 양쪽에서 돈다. 계약 변경(안내 화면, EDL 새 필드)은 작업 하나에서 스키마·백엔드·화면·작업자를 함께 바꾼다.

**스택:** Python 3.12, FFmpeg 8.1(Homebrew, libass 없음), mlx-whisper, Pillow, httpx, pydantic / FastAPI + SQLAlchemy + alembic / Next.js.

**설계:** `docs/design/worker-mac-pipeline.md` (실행하는 사람은 둘 다 읽는다)

## 전체 제약
- 작업자는 `backend/`를 import하지 않는다. HTTP와 R2로만 만난다(`worker/CLAUDE.md`).
- 의존성은 버전을 고정한다. 맥 전용 패키지(`mlx-whisper`)는 `worker/requirements-mac.txt`에 따로 둔다. CI(ubuntu)는 이 파일을 설치하지 않는다.
- 새 패키지 설치, 모델 내려받기(약 1.6GB), 글꼴 파일 내려받기는 **하기 전에 사람에게 묻는다**(controller가 묻고 답을 받아 전달).
- 부담 한도(설계 3장): FFmpeg `-threads 4` 이하, 인코더 `h264_videotoolbox`, 작업 하나씩, 작업자 최대 메모리 8GB 이하, 임시 폴더는 작업이 끝나면 지운다.
- FFmpeg가 필요한 테스트는 `shutil.which("ffmpeg")`가 없으면 건너뛴다. CI에는 ffmpeg를 설치해 실제로 돌게 한다(작업 1).
- 자막 텍스트는 사용자 데이터다. LLM에는 데이터로만 넣고 응답은 항상 검증한다.
- 맥북 작업자는 `http://localhost:8001`에만 연결한다.
- 계약을 바꾸는 커밋은 `backend/tests/pure/editing/test_contracts.py`를 통과해야 한다.
- 수치: 숏츠 2~5개, 길이 15~60초, 훅 제목 20자 안팎(최대 40자), 자막 조각 두 줄 이하, 안내 화면 마지막 2초, 채널 이름 30자·링크 200자 이하(`http://`·`https://`만), 출력 1080×1920.

## 검토 때 특히 볼 것
1. 오디오가 없는 영상, 첫 몇 초가 조용한 영상: preprocess가 `silent`/`speech`를 맞게 정하고, analyze가 조용한 구간에 문장을 만들지 않는다(작업 2·3 테스트).
2. 세로로 찍은 휴대폰 영상(회전 메타데이터 90°, 1080×1920 원본): 렌더가 눕히지 않고 9:16을 그대로 채운다(작업 6 테스트).
3. 자막 검토에서 문장을 지우거나(빈 문자열) 크게 고친 경우: plan이 단어 시각 대신 글자 비율로 나누고, 빈 문장은 자막을 만들지 않는다(작업 5 테스트).
4. 아주 긴 한 문장(20초 넘는 문장, 100자 넘는 문장): 자막 조각이 두 줄을 넘지 않는다(작업 5 테스트).
5. 안내 화면 입력에 이모지·아주 긴 링크·`javascript:` 링크: 서버가 거부하거나 화면에서 넘치지 않는다(작업 4·6 테스트).

---

### 작업 1: 파일 주고받기와 미디어 읽기

**파일:**
- 만들기: `worker/runner/io.py`, `worker/media/__init__.py`, `worker/media/probe.py`
- 수정: `.github/workflows/ci.yml`(작업자 단계 전에 `sudo apt-get install -y ffmpeg`)
- 테스트: `worker/tests/test_io.py`, `worker/tests/test_probe.py`, `worker/tests/conftest.py`(합성 영상 픽스처)

**만드는 것:**
```python
# runner/io.py — URL이 file:// 이면 로컬 복사, http(s)면 httpx 스트리밍
def download_source(ctx: Context, dest: Path) -> Path
def put_artifact(ctx: Context, name: str, src: Path, content_type: str) -> None   # ctx.artifact_urls([name], [])["put"][name]
def get_artifact(ctx: Context, name: str, dest: Path) -> Path                    # ctx.artifact_urls([], [name])["get"][name]
# media/probe.py
@dataclass(frozen=True)
class MediaInfo: duration: float; width: int; height: int; rotation: int; has_audio: bool
def probe(path: Path) -> MediaInfo      # ffprobe JSON. width·height는 회전을 적용한 화면 크기
def silences(path: Path, *, noise_db: float = -35, min_s: float = 0.6) -> list[tuple[float, float]]  # ffmpeg silencedetect
```
- 픽스처 `make_video(tmp_path, seconds, *, audio: "tone"|"silence"|None, size="640x360", rotate=0) -> Path`: ffmpeg lavfi(`testsrc2`, `sine`/`anullsrc`)로 만든다.

- [ ] **1단계: 실패하는 테스트 작성**
  - `test_download_source_copies_file_url`: `ctx.job.source_url = "file://…/a.mp4"` → `dest` 내용이 같다.
  - `test_put_and_get_artifact_file_urls`: 가짜 `artifact_urls`가 `file://` URL을 돌려줄 때 put 뒤 get한 내용이 같다.
  - `test_put_artifact_http_uses_put_with_content_type`: `httpx.MockTransport`로 메서드 `PUT`, 헤더 `Content-Type`을 확인한다.
  - `test_probe_reads_duration_size_audio`: 3초 640×360 tone 영상 → `duration≈3.0(±0.1)`, `(640,360)`, `has_audio=True`. 오디오 없는 영상 → `has_audio=False`.
  - `test_probe_applies_rotation`: `rotate=90` 메타데이터 영상 → `(width,height)==(360,640)`, `rotation==90`.
  - `test_silences_finds_silent_span`: 앞 2초 무음 + 2초 tone → 첫 구간 시작 0, 끝 2.0(±0.2).
- [ ] **2단계:** `cd worker && .venv/bin/pytest tests/test_io.py tests/test_probe.py -q` → import 오류로 실패.
- [ ] **3단계:** 위 함수 구현. ffprobe·ffmpeg는 `subprocess.run([...], check=True, capture_output=True)`로 부르고 셸을 쓰지 않는다.
- [ ] **4단계:** 같은 명령 → 통과. `./scripts/check.sh` 통과.
- [ ] **5단계: 커밋·푸시** `feat(worker): 산출물 주고받기와 ffprobe 미디어 정보` (CI에서 ffmpeg 테스트가 건너뛰지 않고 돌았는지 `gh run view --log`로 확인)

### 작업 2: preprocess 처리기

**파일:** 만들기 `worker/runner/handlers/preprocess.py`, 수정 `worker/runner/handlers/__init__.py`, 테스트 `worker/tests/test_preprocess_handler.py`

**쓰는 것:** 작업 1의 `download_source`, `probe`, `silences`.
**만드는 것:** `handle_preprocess(job: Job, ctx: Context) -> dict` → `{"media_kind": "speech"|"silent", "persons": []}`; 상수 `SPEECH_MIN_RATIO`(만드는 사람이 정함, 시작값 0.2).

- [ ] **1단계: 테스트**
  - `test_tone_audio_is_speech`: 4초 tone → `{"media_kind": "speech", "persons": []}`.
  - `test_no_audio_is_silent`, `test_all_silence_is_silent`(4초 anullsrc).
  - `test_registered`: `"preprocess" in HANDLERS`.
  - `test_temp_dir_removed`: 처리 뒤 처리기가 만든 임시 폴더가 남지 않는다(`tempfile.tempdir`를 `tmp_path`로 바꿔 확인).
- [ ] **2단계:** 실패 확인. **3단계:** 구현(말소리 비율 = 1 − 무음 길이 합 / 전체 길이). **4단계:** 통과, `check.sh`.
- [ ] **5단계: 커밋·푸시** `feat(worker): preprocess 처리기(음성 판정, 인물 없음)`

### 작업 3: analyze 처리기(받아쓰기)

> 시작 전에 controller가 사람에게 묻는다: `mlx-whisper` 설치(맥 전용, `requirements-mac.txt`)와 `large-v3-turbo` 모델 내려받기(약 1.6GB). 허락 전에는 1~4단계(가짜 받아쓰기로 테스트)까지만 한다.

**파일:** 만들기 `worker/stt/__init__.py`, `worker/stt/whisper.py`, `worker/runner/handlers/analyze.py`, `worker/requirements-mac.txt`; 수정 `worker/runner/handlers/__init__.py`; 테스트 `worker/tests/test_analyze_handler.py`

**만드는 것:**
```python
# stt/whisper.py
@dataclass(frozen=True)
class Word: start: float; end: float; text: str
@dataclass(frozen=True)
class SttSegment: segment_id: str; start: float; end: float; text: str; words: list[Word]
Transcriber = Callable[[Path], list[SttSegment]]
def mlx_transcriber(model: str = "mlx-community/whisper-large-v3-turbo") -> Transcriber   # mlx_whisper는 함수 안에서 import
def drop_hallucinations(segs: list[SttSegment], silent: list[tuple[float, float]], *, overlap: float = 0.8) -> list[SttSegment]
# handlers/analyze.py
def handle_analyze(job: Job, ctx: Context, *, transcribe: Transcriber | None = None) -> dict
```
- analyze는 원본을 16kHz 모노 wav로 뽑아(`ffmpeg -threads 4`) 받아쓰고, 길이의 `overlap` 이상이 무음 구간과 겹치는 문장을 버린다. `analysis/stt.json`(`{"segments": [SttSegment…]}`)을 `put_artifact`로 올리고 결과 `{"transcript": [{segment_id,start,end,text}]}`를 돌려준다. `payload.media_kind == "silent"`면 받아쓰지 않고 `{"transcript": []}`.
- `segment_id`는 `s0`, `s1`, … 순서.
- whisper 설정: 언어 `ko`, `word_timestamps=True`, `condition_on_previous_text=False`.

- [ ] **1단계: 테스트(가짜 transcriber)**
  - `test_speech_returns_transcript_and_uploads_stt_json`: 가짜가 두 문장 반환 → 결과 transcript 두 개, 저장된 `analysis/stt.json`에 words 포함.
  - `test_silent_payload_skips_transcribe`: 가짜가 불리면 실패.
  - `test_drops_sentence_inside_silence`: 무음 [0,3] 안의 문장 [0.5,2.5]는 버려지고 [3.2,5.0] 문장은 남는다.
  - `test_registered`.
- [ ] **2단계:** 실패 확인. **3단계:** 구현. **4단계:** 통과, `check.sh`.
- [ ] **5단계(허락 뒤):** `worker/.venv/bin/pip install -r worker/requirements-mac.txt`, 사람이 준 시험 영상 하나로 `mlx_transcriber()`를 직접 불러 문장 수·처음 세 문장·걸린 시간·최대 메모리(`/usr/bin/time -l`)를 보고에 적는다.
- [ ] **6단계: 커밋·푸시** `feat(worker): analyze 처리기(mlx-whisper 받아쓰기, 무음 문장 거르기)`

### 작업 4: 계약 변경 — 안내 화면 입력과 EDL 새 필드

**파일:**
- 스키마: `docs/spec/edl.schema.json`, `docs/spec/editing-worker-contract.md`(3장 plan payload, 6장 EDL 표)
- 백엔드: `backend/apps/editing/app/dtos/edl.py`, `app/dtos/project_dtos.py`(`ConfirmTranscriptCommand.end_card`), `adapter/inbound/api/schemas/project_schemas.py`(`ConfirmTranscriptRequest.end_card`), `adapter/inbound/mappers/*`, `domain/entities/project.py`(`confirm_transcript(edits, now, end_card=None)`), 새 값 객체 `domain/value_objects/end_card.py`, `adapter/outbound/orms/project_orm.py` + `orm_mappers`, `app/use_cases/_shared.py`(`plan_payload`), 새 alembic 리비전(`db-migration` 스킬)
- 화면: `frontend/contracts/editing.ts`, `frontend/components/screens/TranscriptScreen.tsx`
- 테스트: `backend/tests/pure/editing/test_edl.py`, `test_project_entity.py`, `test_project_use_cases.py`, `test_contracts.py`(키 일치), 통합 테스트의 자막 확정 API

**만드는 것:**
- 요청: `ConfirmTranscriptRequest.end_card: {channel_name: str | None (≤30, 앞뒤 공백 제거, 빈 문자열은 None), video_url: str | None (≤200, http/https만)} | None = None`
- 저장: `editing_projects.end_card` JSONB nullable(기존 행은 NULL).
- plan payload: `{"media_kind", "transcript", "end_card": {"channel_name": str|None, "video_url": str|None}}`(입력이 없으면 둘 다 null).
- EDL v0 선택 필드: `hook_title: str | None (≤40)`, `end_card: str | None (≤100)`, `SubtitleCue.emphasis_words: list[str] (≤10개, 각 ≤50자, 기본 [])`. `version`은 1 그대로.
- 화면: 자막 확정 버튼 위에 접힌 영역 "마지막 안내 화면(선택)" 안에 입력 칸 두 개(`name="channel_name"`, `name="video_url"`, `type="url"`, `autocomplete="off"`), 설명 한 줄 "비워 두면 '전체 영상이 궁금하다면'이 나와요". 편집실 디자인 토큰만 쓴다.

- [ ] **1단계: 테스트**
  - `test_edl_accepts_hook_title_end_card_emphasis_words`, `test_edl_rejects_hook_title_over_40`, `test_edl_rejects_emphasis_words_over_10`.
  - `test_confirm_transcript_stores_end_card` / `test_plan_payload_includes_end_card`(없으면 `{"channel_name": None, "video_url": None}`).
  - `test_end_card_rejects_javascript_url`(`javascript:alert(1)` → 422), `test_end_card_blank_channel_is_none`(`"  "` → None), `test_end_card_channel_over_30_rejected`.
  - `test_edl_schema_matches_model`가 새 키로 통과(스키마 갱신).
- [ ] **2단계:** `cd backend && .venv/bin/pytest -q` → 새 테스트 실패.
- [ ] **3단계:** 백엔드·스키마·마이그레이션 구현(마이그레이션은 upgrade → downgrade -1 → upgrade 확인). 작업자 `llm`/plan은 아직 새 필드를 쓰지 않아도 된다.
- [ ] **4단계:** 화면 입력 칸과 `ConfirmTranscriptRequest` 타입. `npm run typecheck`.
- [ ] **5단계:** `./scripts/check.sh` 통과. 로컬(8001·3000)에서 자막 검토 화면에 칸이 보이고 비워도 확정된다(스크린샷 1장).
- [ ] **6단계: 커밋·푸시** `feat: 마지막 안내 화면 입력과 EDL 훅 제목·강조 단어 필드`. 푸시 뒤 `deploy-check` 스킬로 운영 백엔드가 마이그레이션을 적용하고 떴는지 확인한다.

### 작업 5: plan — 홍보용 하이라이트, 훅 제목, 자막 조각

**파일:** 수정 `worker/llm/tasks.py`, `worker/runner/handlers/plan.py`; 만들기 `worker/plan/__init__.py`, `worker/plan/subtitles.py`, `worker/plan/end_card.py`; 테스트 `worker/tests/test_llm.py`, `test_plan_handler.py`, `test_subtitles.py`

**쓰는 것:** 작업 1 `get_artifact`, 작업 3 `analysis/stt.json` 형식(`SttSegment`), 작업 4의 EDL 새 필드와 plan payload `end_card`.
**만드는 것:**
```python
# llm/tasks.py — ShortPlan에 필드 추가
class ShortPlan: title: str; hook_title: str (1~40자); segment_ids: list[str]; emphasis: dict[str, list[str]]  # segment_id → 강조 단어(그 문장 안에 실제로 있는 단어만)
MIN_SHORT_SECONDS = 15; MAX_SHORT_SECONDS = 60
# plan/subtitles.py
@dataclass(frozen=True)
class Cue: start: float; end: float; text: str; emphasis_words: list[str]
def chunk_sentence(text: str, start: float, end: float, words: list[Word] | None, *, max_chars: int = 16, max_lines: int = 2) -> list[Cue]
# words가 None(고친 문장)이면 글자 수 비율로 시간을 나눈다. 빈 text는 []
# plan/end_card.py
def end_card_text(channel_name: str | None, video_url: str | None) -> str
```
- `end_card_text`: 채널 이름이 있으면 `"{channel_name}에서 전체 영상 보기"`, 링크만 있으면 링크에서 `https://`·`www.`를 뗀 글자, 둘 다 없으면 `"전체 영상이 궁금하다면"`.
- SPLIT 지시를 설계 1장대로 바꾼다: 궁금증을 남기는 구간, 결말을 다 보여 주지 않음, 가장 센 문장에서 시작, 15~60초, 훅 제목은 대사에서 만든 궁금증 문구. 검사: 길이 15~60초 밖이면 다시 묻는 기존 흐름을 따른다. 문장이 적어 15초를 못 채우면 가장 긴 연속 구간을 받는다(만드는 사람이 기준을 정하고 테스트로 고정).
- plan 처리기: `analysis/stt.json`을 받아 segment_id별 words를 찾고, 문장 text가 stt 원문과 다르면 고친 문장으로 보고 `words=None`. EDL에 `hook_title`, `end_card`, 조각난 `subtitles`(출력 기준 초, `emphasis_words` 포함)를 넣는다. stt.json이 없으면(옛 프로젝트) 모든 문장을 글자 비율로 나눈다.

- [ ] **1단계: 테스트**
  - `test_chunk_uses_word_times`: 단어 6개 문장 → 조각 시작·끝이 단어 시각과 같다, 각 조각 `len(text) <= 32`이고 줄 수 ≤ 2.
  - `test_chunk_edited_sentence_splits_by_chars`: words=None, 20자·4초 → 조각 시간 합 4초, 순서대로 이어짐.
  - `test_chunk_empty_text_returns_nothing`, `test_chunk_very_long_sentence_never_over_two_lines`(120자).
  - `test_end_card_text_variants`(세 경우).
  - `test_split_rejects_hook_title_over_40`, `test_split_rejects_short_over_60s`, `test_split_rejects_emphasis_word_not_in_sentence`.
  - `test_plan_handler_builds_marketing_edl`: 가짜 LLM + 가짜 stt.json → EDL에 `hook_title`, `end_card`, 조각 자막, 모든 자막 `end <= 출력 길이`.
  - `test_plan_prompt_keeps_transcript_as_data`: 기존 인젝션 방어 테스트가 그대로 통과.
- [ ] **2단계:** 실패 확인. **3단계:** 구현. **4단계:** 통과, `check.sh`.
- [ ] **5단계:** `CUTPICK_LLM_LIVE=1`로 실제 호출 테스트 한 번(비용 발생, 사람에게 묻고), 결과 훅 제목·구간을 보고에 적는다.
- [ ] **6단계: 커밋·푸시** `feat(worker): 홍보용 하이라이트 고르기, 훅 제목, 자막 조각`

### 작업 6: render 처리기

> 시작 전에 controller가 사람에게 묻는다: `Pillow` 설치, Pretendard 글꼴(OTF, SIL OFL, 몇 MB)을 `worker/assets/fonts/`에 넣기(라이선스 파일 함께).

**파일:** 만들기 `worker/render/__init__.py`, `worker/render/overlays.py`, `worker/render/compose.py`, `worker/runner/handlers/render.py`, `worker/assets/fonts/`; 수정 `handlers/__init__.py`, `requirements.txt`; 테스트 `worker/tests/test_overlays.py`, `test_render_handler.py`

**쓰는 것:** 작업 1 `download_source`·`put_artifact`·`probe`, 작업 4 EDL 필드.
**만드는 것:**
```python
# render/overlays.py — 1080×1920 투명 PNG
def hook_title_png(text: str, dest: Path) -> Path      # 위쪽 띠, 최대 2줄, 넘치면 글자 크기를 줄인다
def subtitle_png(text: str, emphasis_words: list[str], dest: Path) -> Path   # 아래쪽 1/3, 테두리, 강조 단어 노란색(#f2c14e)
def end_card_png(text: str, dest: Path) -> Path
# render/compose.py
def build_command(src: Path, info: MediaInfo, edl: dict, overlays: list[tuple[Path, float, float]], out: Path) -> list[str]
# overlays: (png, 출력 기준 시작초, 끝초). 컷은 trim/atrim + concat, 9:16 중앙 크롭 후 1080×1920, overlay enable='between(t,a,b)',
# -c:v h264_videotoolbox -b:v 8M -c:a aac -threads 4. 안내 화면은 [출력 길이−2, 출력 길이]
def handle_render(job: Job, ctx: Context) -> dict      # {"outputs": [{"short_id", "output_name": "shorts/{short_id}.mp4"}]}
```
- 원본이 이미 세로(화면 크기 기준 높이 > 너비)면 크롭 없이 1080×1920에 맞춘다(비율이 다르면 가운데를 자른다).
- `h264_videotoolbox`가 없는 환경(CI 리눅스)에서는 `libx264 -preset veryfast`로 바꾼다(`ffmpeg -encoders`로 확인).
- 자막 PNG는 같은 문구가 반복돼도 조각마다 만든다(단순하게). 숏츠 하나가 끝나면 PNG를 지운다.

- [ ] **1단계: 테스트**
  - `test_subtitle_png_size_and_alpha`: 1080×1920 RGBA, 아래 1/3 밖은 완전 투명.
  - `test_hook_title_long_text_fits_two_lines`(40자): 띠 밖으로 나가지 않는다(불투명 픽셀이 위쪽 띠 범위 안).
  - `test_end_card_png_handles_emoji_and_long_url`: 예외 없이 만들어지고 화면 폭을 넘지 않는다.
  - `test_build_command_uses_hw_encoder_and_threads`: 명령에 `h264_videotoolbox`(또는 대체 인코더), `-threads 4`, overlay `enable` 구간이 들어 있다.
  - `test_render_handler_outputs_9x16`(ffmpeg 필요): 6초 640×360 tone 영상 + EDL(cut [1,5], 자막 2개, hook_title, end_card) → 결과 `probe`가 1080×1920, 길이 4.0(±0.15), 오디오 있음, `shorts/short-1.mp4`가 저장소에 있다.
  - `test_render_portrait_rotated_source`: `rotate=90` 원본 → 결과 1080×1920, 화면이 눕지 않음(가운데 프레임의 가로·세로 밝기 패턴으로 간단 확인 또는 probe 크기 확인).
- [ ] **2단계:** 실패 확인. **3단계:** 구현. **4단계:** 통과, `check.sh`.
- [ ] **5단계: 커밋·푸시** `feat(worker): render 처리기(9:16, 훅 제목·자막·안내 화면, 하드웨어 인코딩)`

### 작업 7: 로컬 한 파일 명령

**파일:** 만들기 `worker/runner/local.py`(`python -m runner.local`로 실행, 폴링 루프 `__main__.py`는 건드리지 않음); 수정 `.gitignore`(`worker/samples/`, `worker/out/`); 테스트 `worker/tests/test_local_run.py`

**쓰는 것:** 작업 2·3·5·6 처리기, 작업 1 io(file:// 경로).
**만드는 것:** `run_local(video: Path, out_dir: Path, *, transcribe: Transcriber | None = None, llm_run: Runner | None = None, channel_name: str | None = None, video_url: str | None = None) -> list[Path]`
- `LocalContext`: `artifact_urls`가 `out_dir/artifacts/` 아래 `file://` URL을 준다. 처리기 순서 preprocess → analyze → plan → render. 자막 검토는 건너뛴다(받아쓴 그대로). 마지막에 `out_dir/shorts/*.mp4`와 `out_dir/report.json`(숏츠별 제목·훅 제목·구간·자막 수, 단계별 걸린 시간)을 남긴다.
- CLI: `python -m runner.local <영상> --out <폴더> [--channel 이름] [--url 링크]`. 작업자 전체를 `nice -n 10`으로 띄우는 방법을 `--help`에 적는다.

- [ ] **1단계: 테스트** `test_run_local_end_to_end_with_fakes`(ffmpeg 필요): 20초 tone 영상 + 가짜 transcriber(문장 6개) + 가짜 LLM(숏츠 2개) → `shorts/` 에 mp4 2개, `report.json`에 2개 항목.
- [ ] **2단계:** 실패 확인. **3단계:** 구현. **4단계:** 통과, `check.sh`.
- [ ] **5단계: 커밋·푸시** `feat(worker): 로컬 영상 하나로 숏츠를 뽑는 명령`

### 작업 8: 실제 영상으로 끝까지, 부담 측정, 문서

> 사람 손이 필요한 작업이다. controller가 직접 하거나 사람에게 요청한다: 시험 영상 2~3개를 `worker/samples/`에 두기, 로컬 화면에서 로그인·업로드.

**파일:** 수정 `worker/runner/config.py`(필요하면 `CUTPICK_API_BASE` 기본값 안내), `worker/.env.example`, `docs/design/worker-runner.md`(맥북 실행 안내), `worker/CLAUDE.md`(폴더 목록), `docs/plans/planA.md` 8·9장 상태, 만들기 `docs/review-verification/worker-mac-pipeline.md`

- [ ] **1단계:** 가장 긴 시험 영상(10분 가까이)으로 `/usr/bin/time -l nice -n 10 worker/.venv/bin/python -m runner.local …` 실행. 기준: 최대 메모리 8GB 이하, 끝까지 성공. 단계별 시간과 최대 메모리를 기록한다. 넘으면 모델을 `small`로 내리고 다시 잰다.
- [ ] **2단계:** 로컬 백엔드(8001)·화면(3000)·작업자(`CUTPICK_API_BASE=http://localhost:8001`)로 업로드 → 인물 화면(얼굴 없음) → 자막 검토(안내 화면 입력) → 결과 다운로드까지 한 번. 스크린샷.
- [ ] **3단계:** 자동 규칙 검사 결과(숏츠 2~5개, 15~60초, 자막이 출력 안, 조용한 구간 문장 없음)를 `report.json`으로 확인해 기록.
- [ ] **4단계:** 문서 갱신(위 파일). `check.sh` 통과.
- [ ] **5단계: 커밋·푸시** `docs: 맥북 파이프라인 실행 안내와 검증 기록`
- [ ] **6단계:** 사람에게 결과 숏츠 경로를 넘기고 "괜찮다 / 아니다 + 이유"를 받는다. 그 피드백은 새 작업으로 다룬다(이 계획 밖).
