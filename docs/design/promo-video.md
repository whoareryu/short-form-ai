# 사진으로 홍보 영상 만들기

허브: [루트 CLAUDE.md](../../CLAUDE.md)

상태: 승인됨 (2026-12-10). 구현은 6장 작업자 계약을 `docs/spec/editing-worker-contract.md`와 스키마에 먼저 고정한다.

## 1. 왜
가게나 상품을 홍보하려는 사람은 긴 영상이 없어도 사진 몇 장은 있다. 사진 1~5장과 "무엇을 홍보하는지" 프롬프트를 주면 SNS용 세로 홍보 영상 한 편을 만들어 준다(사용자 요청 2026-12-10: "마케팅용 홍보 영상을 프롬프트로", "이미지와 함께 프롬프트를 주면 그것을 알맞게 영상으로", "꼭 홍보하고자 하는 것의 이미지를 추가하라고 해야 한다").

## 2. 목표·하지 않는 것·실패로 보는 것
- 목표
  - 사진 1~5장(필수)과 프롬프트(필수)로 15~30초 세로 1080×1920 영상 한 편.
  - 순서: 훅 문구 → 사진 장면들(확대·이동 움직임 + 장점 문구) → 마지막 가게 이름·행동 유도 카드.
  - 배경음악(CC0)과 글자. 비용 0원(Claude는 사용자 로그인, 렌더는 FFmpeg).
  - 결과 화면에서 훅 문구를 고치면 그 영상만 다시 만든다(지금 훅 제목 고치기와 같은 흐름).
- 하지 않는 것(이번 범위 밖)
  - 음성(TTS). 무음 영상 TTS를 만든 뒤 붙인다. → `docs/design/promo-narration.md`에서 더함
  - 장면 문구·순서·움직임 고치기 UI. 훅 문구만 고친다.
  - 생성형 AI로 새 영상·사진 만들기(비용, 라이선스). 사진에 없는 것을 그려 넣지 않는다.
  - HEIC 사진. 받지 않고 JPG·PNG·WEBP로 올려 달라고 안내한다.
- 실패로 보는 것
  - 사진 없이 만들어지는 것. 사진이 0장이면 만들기 버튼이 눌리지 않는다.
  - 사진에 없는 내용(가격, 효능, 수상 경력 등)을 문구로 지어내는 것. 문구는 프롬프트와 사진에 있는 것만 쓴다.
  - 문구가 화면 밖으로 나가거나 사진 속 상품을 가리는 것.

## 3. 방법 (사용자 선택: 방식 1)
| 방식 | 내용 | 고르지 않은 이유 |
| --- | --- | --- |
| **1. Claude 장면 구성표 + FFmpeg 렌더** | Claude가 사진과 프롬프트를 보고 장면 구성표(JSON)를 쓰고, 작업자가 FFmpeg로 렌더한다 | (선택) 사진마다 연출이 달라지고 0원, 지금 구조를 그대로 탄다 |
| 2. 고정 템플릿 | 레이아웃을 정해 두고 문구만 채운다 | 영상이 모두 비슷해 홍보 매력이 떨어진다 |
| 3. 웹 화면을 영상으로 녹화(Remotion 등) | 가장 화려한 모션그래픽 | 작업자에 Node·헤드리스 크롬, 느린 렌더, 회사 규모에 따른 유료 라이선스 |

구조는 새 BC가 아니라 기존 `editing` BC에 "사진 프로젝트" 종류를 더한다(Claude 결정). 업로드·작업 큐·결과 화면·다시 만들기를 그대로 쓰고, 새 BC로 떼면 작업 큐를 따로 만들어야 한다.

## 4. 흐름
```
[사진 1~5장 + 프롬프트 올리기] → awaiting_upload → uploaded
  → COMPOSE 작업(planning) : Claude가 장면 구성표를 쓴다
  → PROMO_RENDER 작업(rendering) : FFmpeg로 영상 한 편
  → done (결과 화면, 훅 문구 고치기 → PROMO_RENDER 다시)
```
주인공 고르기·자막 검토 단계는 없다. 실패·재시도는 지금 규칙(`fail`, `retry`, 최대 3회)을 그대로 쓴다.

## 5. 백엔드 (`editing`)
- `Project`에 `kind: ProjectKind`(`video` | `photo`, 기존 행은 `video`)와 사진 프로젝트용 `prompt: str | None`을 더한다. DB 컬럼 `kind` String(20) NOT NULL 기본 `video`, `prompt` Text NULL(`db-migration` 스킬).
- 사진 프로젝트 만들기: `POST /api/v1/projects/photo` 본문 `{prompt, photos: [{filename, content_type, size_bytes}]}`.
  - 검증: 사진 1~5장, `image/jpeg`·`image/png`·`image/webp`, 장당 15MB 이하, 프롬프트 1~500자. 어기면 422(`InvalidUpload`).
  - 응답: 사진마다 presigned PUT URL. 저장 위치는 `projects/{id}/artifacts/inputs/{n}.{ext}`(n은 1부터). 작업자가 지금 `get_artifact`로 그대로 받을 수 있다.
  - 올리기 완료는 기존 `POST /upload-complete`를 쓴다. 사진 프로젝트면 사진이 모두 있는지 `head`로 확인하고 `COMPOSE` 작업을 만든다.
- `JobKind`에 `COMPOSE`, `PROMO_RENDER`를 더한다. 같은 값을 복사해 둔 곳(`JobKindName`, 프론트 `contracts/editing.ts`, `lib/flow.ts`)도 맞춘다.
- `CompleteJobService` 처리기 표에 `_record_compose`(구성표 검증 → `Short` 하나 저장 → `PROMO_RENDER`)와 `_record_promo_render`(→ done)를 더한다.
- 결과 저장: 숏폼 하나(`short_id` = `promo-1`)로 `Project.shorts`에 둔다. `Short.edl`(불투명 값)에 장면 구성표를 넣고, `start`=0, `end`=영상 길이(초)로 둔다. 결과 목록·내려받기는 지금 `ListShortsService`를 그대로 쓴다.
- 훅 문구 고치기: 기존 `POST /shorts/{short_id}/hook-title`을 쓴다. 사진 프로젝트면 구성표의 `hook_title`을 바꾸고 `RENDER` 대신 `PROMO_RENDER`를 만든다.

## 6. 작업자 계약 (`docs/spec/editing-worker-contract.md`에 더한다)
- `compose` payload: `{"prompt": str, "photos": ["inputs/1.jpg", …]}` → 결과 `{"storyboard": Storyboard}`.
- `promo_render` payload: `{"storyboard": Storyboard, "photos": [...]}` → 결과 `{"outputs": [{"short_id": "promo-1", "output_name": "shorts/promo-1.mp4", "duration": 18.4}]}`. `duration`(초, 0 초과 60 이하)은 선택이고, 음성을 넣어 실제 길이가 구성표 계산과 달라질 때 보낸다. 있으면 숏폼의 `end`를 `start + duration`으로 바꾼다.
- `Storyboard`(백엔드 pydantic과 `docs/spec/job-results.schema.json`이 같은 키, `test_contracts.py`가 검사):
```json
{"hook_title": "말차 라떼, 오늘부터 시작",
 "scenes": [{"photo": 1, "motion": "zoom_in", "caption": "제주 말차를 직접 갈아", "caption_at": "bottom", "seconds": 3.5}],
 "end_card": {"title": "카페 소소", "cta": "지금 매장에서 만나요"},
 "music": "bright"}
```
- 규칙(어기면 422): `hook_title` 1~40자(키 이름은 지금 EDL과 같게 해서 훅 제목 고치기·결과 목록 코드를 그대로 쓴다), `scenes` 3~8개, `photo`는 1~사진 수, 모든 사진이 한 번 이상 나온다, `motion`은 `zoom_in`·`zoom_out`·`pan_left`·`pan_right`·`pan_up`·`pan_down`·`static` 중 하나, `caption` 0~60자, `caption_at`은 `top`·`bottom`, `seconds` 2~8, `end_card.seconds` 2.5~5(생략하면 2.5), 장면 합 + 훅 1.5초 + `end_card.seconds`가 15~30초, `end_card.title` 1~20자, `cta` 0~25자, `music`은 `calm`·`bright`·`upbeat` 중 하나.

## 7. 작업자
- `compose` 처리기: 사진을 받아 긴 변 1024 JPEG로 줄이고, `run_claude`에 사진(이미지 블록)과 프롬프트를 넣는다. 프롬프트는 사용자 데이터라 지시가 아니라 데이터 블록으로 넣고(`_GUARD` 방식), 응답은 pydantic + 규칙 검사, 형식 위반이면 한 번 다시 묻는다(`pick_scenes`와 같은 방식, 선례는 `devlog/script.py`).
  - 지시: 사진과 프롬프트에 있는 사실만 쓴다. 가격·효능·순위 같은 주장을 지어내지 않는다. 상품이 가장 잘 보이는 사진을 첫 장면에 둔다.
  - 문구 위치(Claude 결정): 장면마다 `caption_at`을 사진 속 상품이 없는 쪽(위 또는 아래)으로 고른다. 렌더는 `bottom`이면 아래 자막 자리(자막 띠 980~1120, 가운데 1050, 58px 한 줄 조각, 2026-12-27 릴스 자막 배치 가이드 `docs/design/reels-safe-zone.md`), `top`이면 훅 자리(y≈372 중심, 사진 자리 460 위)에 둔다. 훅은 첫 1.5초뿐이고 첫 장면 문구는 늘 아래라 겹치지 않는다. 끝 카드 동안 뒤 장면은 흐린다(안내 문구가 사진 속 글자와 겹쳐 보이지 않게, 2026-12-10). 훅 문구는 첫 장면 위쪽 띠에 지금처럼 둔다. 상품이 화면 전체를 채워 피할 곳이 없으면 아래에 두고, 사람 눈 확인에서 가림을 본다. 훅 자리는 첫 장면 화면의 얼굴(YuNet)을 피해 160~980 사이로 옮긴다(글자는 인스타 위 UI를 피해 y 300보다 위로 올리지 않는다). 눈을 가장 피하고, 얼굴이 없으면 위쪽 그대로다(2026-12-15, `render.promo.hook_band_top`).
  - 장면 사진 순서(우리 계정 릴스, 2026-12-17): 가상 상품·커머스 변형의 구성표(`studio/wording.compose_reel`)는 같은 사진을 이어지는 두 장면에 쓰지 않는다는 규칙을 프롬프트에 넣고, `storyboard_problems`가 기계로 검사해 어기면 한 번 다시 묻는다. 첫 장면 문구가 훅과 같은 낱말을 크게 겹쳐 쓰면(`repeat_problems`, 아래 개발 일지와 같은 검사) 같은 방식으로 다시 묻는다.
  - 끝 카드 이름·행동 유도(Claude 결정, 처음 제안대로 프롬프트에서 뽑는다): `title`은 프롬프트에 있는 가게·브랜드 이름, 없으면 프롬프트나 사진에 보이는 상품 이름. 둘 다 없으면 지어내지 않고 사진 속 상품을 일반 명사로 쓴다(예: "말차 라떼"). `cta`는 프롬프트에 있는 방문·구매 방법만 쓰고, 없으면 사실 주장이 없는 일반 문구("지금 확인해 보세요")를 쓴다. "매장", "온라인 주문" 같은 말은 프롬프트에 있을 때만 쓴다.
- `promo_render` 처리기: 장면마다 사진을 1080×1920로 채운다(세로 비율이 아니면 어두운 미리보기 바탕 `#0B0F17` 위에 통째로, 같은 사진을 흐려 깔지 않는다). 움직임은 FFmpeg `zoompan`으로, 확대는 1.0→1.12, 이동은 화면 폭의 8%. 장면 사이 0.3초 페이드(`xfade`). 첫 화면이 한 사진으로 3초 넘게 멈춰 보이지 않게, 첫 장면은 1.5초(훅이 더 짧으면 훅 끝, `RECUT`)에 같은 사진을 다른 구도로 바로 잘라 잇는다. 사진이 화면을 채운 장면은 1.3배로 키워 가운데보다 조금 위를 잡고(`REFRAME`), 바탕 위에 통째로 둔 가로·정사각 사진은 키우면 좌우가 잘리므로 화면째 0.9배로 줄여 바탕을 넓힌다(`SHRINK`, 귀퉁이가 바탕색이면 통째로 둔 장면으로 본다). 훅이 1.5초보다 길고 다른 구도에서 훅 띠(`hook_band_top`이 고른 자리)가 얼굴을 가리게 되면 훅이 끝난 뒤에 바꾼다. 장면 문구 위치(`caption_at`)는 모델이 원래 구도를 보고 고른 것이라 다른 구도에서 다시 확인하지 않는다. 앞 장면과 같은 사진을 쓰는 장면도 앞 장면 끝 구도와 다른 구도로 둔다(2026-12-17, 서비스 홍보 영상에도 같이 적용). 훅·장면 문구·끝 카드·"AI 음성" 꼬리표는 `render/reelstyle.py` PNG로 덧씌운다(2026-12-17 다시 그림, codex 교차검증 통과): 모두 왼쪽 정렬이고, 사진 위 글자는 줄마다 글자 폭만큼의 잉크 테이프(`#0F172A`)에 밝은 글자로 크기로만 구분한다(훅 Pretendard ExtraBold 80px와 그 위 강조색 짧은 선, 문구 SemiBold 58px, 긴 문장만 42px까지 줄이고 두 줄 길이를 맞춰 나눈다). 꼬리표는 왼쪽 열(y 700 법적 표시, y 766 "AI 음성", 글자 34px `TAG_SIZE`, 2026-12-17 30·28px에서 키움), 끝 카드는 잉크 단색에 강조색(`#2563EB`) 짧은 선, 가게 이름(큰 글자)과 행동 유도. 인스타 UI가 가리는 위 280px·아래 자막 1270 아래·오른쪽 180px에는 글자를 두지 않는다. 훅·문구 끝의 마침표 한 개는 화면에 그릴 때 빼서 문장 끝 모양을 하나로 맞춘다(물음표·말줄임은 두고, 음성 대본은 그대로, `reelstyle.sentence_end`). 두 줄로 나눌 때 지시어(이·그·저·이런·그런·저런)가 앞줄 끝에 홀로 남지 않게 한다(`reelstyle.balance`). 글꼴 SemiBold·JetBrains Mono는 `worker/scripts/fetch_fonts.sh`로 받고(배포 때 없으면 `scripts/deploy.sh`가 받는다), 없으면 ExtraBold로 그린다. 배경음악은 `-16 LUFS`, 앞뒤 페이드(`devlog/video.py`와 같은 방식).
- 배경음악: 작업자용 CC0 곡을 분위기별(`calm`, `bright`, `upbeat`)로 1곡 이상 `worker/assets/music/`(git 무시)에 두고 받기 스크립트와 sha256, `LICENSES.txt`를 둔다. 곡을 받는 것은 사용자 승인 뒤에 한다. `devlog`는 worker를 import하지만 반대는 안 되므로 곡 목록은 worker 쪽에 새로 둔다. 곡은 `devlog/music/LICENSES.txt`에 이미 확인한 CC0 곡에서 분위기별로 고르고, 모자라면 같은 방식(곡 페이지 라이선스 직접 확인)으로 더한다(Claude 결정).
  - 곡 늘리기(2026-12-19, 사용자 결정 "장르마다 2곡"): 후보 40곡(FMA, CC0·CC BY만) 가운데 팝·하우스, 시네마틱·앰비언트, 어쿠스틱·인디, 로파이·칠합에서 2곡씩 8곡을 더했다. 기준은 차례로 ① 2022년 이전 발표(생성형 음악 이전이라 사람 제작 근거가 강함) ② CC0 먼저, 그다음 CC BY ③ Content ID 주의 곡 제외 ④ 연주곡(원본 전체를 faster-whisper large-v3로 받아써 가사가 잡히면 제외) ⑤ 장르 안에서 분위기가 겹치지 않게. 곡·라이선스 문구·출처 표기·사람 제작 근거·sha256은 `worker/assets/music/LICENSES.txt`, 받기는 `worker/scripts/fetch_music.sh`. 분위기(`calm`·`bright`·`upbeat`)는 그대로 두고 분위기마다 곡을 여럿 둔다(`worker/render/music.py`).
  - 돌려 쓰기: `promo_render`·`diary_render`는 프로젝트 id를 열쇠로 곡을 고른다. 같은 프로젝트는 다시 렌더해도(훅 제목 고치기) 같은 곡, 새 프로젝트는 그 분위기에서 가장 오래 안 쓴 곡이라 곡이 둘 이상이면 같은 곡이 연달아 나오지 않는다. 기록은 작업자 PC의 `~/.cache/cutpick/music-recent.json`(`CUTPICK_MUSIC_RECENT`, 최근 200개) 하나이고 작업자가 여럿이면 각자 돈다. 열쇠 없이 부르면(studio 영화 홍보, `harness/checks/promo_check`의 박자 추정) 늘 분위기의 첫 곡(예전 CC0 곡)이다.
  - CC BY 출처 표기: CC BY 곡을 쓰면 끝 카드 아래 줄(`end_card_png`의 `foot`)에 `음악 "곡" by 작가 (CC BY x.x, 편집됨) · freemusicarchive.org`를 적는다(2026-12-17 사용자 결정 "CC BY 출처는 영상 끝"). CC0 곡은 적지 않는다.
  - 곡 파일이 없으면(Claude 결정): 작업을 실패시키지 않고 무음 오디오 트랙으로 렌더하고 경고를 남긴다. CI와 곡을 아직 받지 않은 작업자에서도 돌아야 해서다. 운영 작업자(온프레미스 WSL PC, `docs/ARCHITECTURE.md`)에는 출시 전에 곡을 받아 두는 것을 계획 단계에 넣는다.

## 8. 화면
- 첫 화면에 입구 두 개를 나란히 둔다.
```
[ 새 프로젝트 ]
 ┌─────────────────┐  ┌─────────────────────┐
 │ 긴 영상 올리기    │  │ 사진으로 홍보 영상    │
 │ → 숏폼 골라 편집  │  │ 사진 1~5장 + 프롬프트 │
 └─────────────────┘  └─────────────────────┘
```
- 사진 홍보 화면: 사진 놓기(1~5장, 미리보기와 빼기 버튼), 프롬프트 입력(예시 문구: "성수동 카페 소소의 새 메뉴 말차 라떼를 홍보해 줘. 20대 직장인 대상"), 만들기 버튼. 사진이 0장이면 버튼이 꺼지고 "홍보할 상품·가게 사진을 1장 이상 올려 주세요"를 보인다.
- 진행 화면은 지금 단계 표시를 쓰되 사진 프로젝트는 "올리기 → 구성 → 만들기 → 완료" 네 단계.
- 결과 화면은 지금 `ResultScreen`·`ShortCard`와 훅 문구 고치기를 그대로 쓴다.

## 9. 확인 기준
- 백엔드: 사진 수·형식·크기·프롬프트 검증, 상태 전이, 구성표 규칙 위반 422, 훅 문구 고치기가 `PROMO_RENDER`를 만드는지(순수 테스트 + 통합 테스트).
- 작업자: 가짜 claude 실행기로 compose 검증·재질문, 실제 FFmpeg로 3장면 렌더 결과가 1080×1920, 길이 = 구성표 합 ±0.2초, 오디오 트랙 있음.
- 사람 눈: 실제 사진 3장(카페 메뉴 등)으로 한 편을 만들어 프레임을 보고, 문구가 사진에 없는 사실을 지어내지 않았는지 확인한다.
- `scripts/check.sh` 통과.

## 10. 만드는 사람이 정할 것
- `zoompan` 세부(프레임 수, 흔들림 없는 보간), 장면 PNG 배치 세부.
- 사진 줄이기·EXIF 회전 처리 방법.
- 진행 화면 문구.
