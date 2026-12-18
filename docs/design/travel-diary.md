# 사진으로 여행일지 만들기

허브: [루트 CLAUDE.md](../../CLAUDE.md)

상태: 설계 (2026-12-18). 사용자 결정(3장)은 확정이고, 메인 추천안(4장)은 되돌릴 수 있으며 사용자 확인 대기다. 정식 계약은 `docs/spec/editing-worker-contract.md`와 `docs/spec/job-results.schema.json`이 맞고, 작업자 PR이 먼저 고친다. 이 문서 7장은 요약이다.

## 1. 왜
카테고리 메뉴(`docs/design/frontend-screens.md`)의 여행일지는 "준비 중(엔진 없음)"이다. 이번 ② 단계는 사진만으로 여행일지를 만든다. 여행 사진 몇 장과 메모를 올리면 날짜순 여행 영상 한 편과 날짜별 일기 글을 돌려준다. 영상 입력은 다음 단계로 미룬다.

## 2. 목표·하지 않는 것·실패로 보는 것
- 목표
  - 사진(jpg·png·webp)과 메모로 세로 영상 1편 + 글(Post: 제목·캡션·해시태그 + 일기 본문 + 날짜별 단락).
  - 장면은 촬영 시각순, 장소는 도시 이름까지만.
  - 사진 홍보 영상(`docs/design/promo-video.md`)의 `compose → promo_render` 엔진을 그대로 쓴다.
- 하지 않는 것
  - 영상 입력, HEIC, AI 음성, 장면 전환 효과음.
  - 동네·가게·주소 수준의 위치. 지도 표시.
- 실패로 보는 것
  - GPS 좌표가 DB·LLM 입력·결과 JSON·로그·산출물(영상 메타데이터 포함) 어디에든 남는 것.
  - 흐림을 켰는데 흐림 없이 영상이 나오는 것.
  - 동행인 이름이 글에 나오는 것.
  - 배경음악 없는 무음 영상.

## 3. 사용자 결정 (바꾸지 않음)
1. 사진 홍보 영상(`/photo`: `compose → promo_render`) 엔진을 재사용한다. 결과는 영상 1편 + 글(Post).
2. 글 LLM은 Claude API(`claude -p`, API 키). 작업 하나 비용 상한 $0.5(기존 `JOB_BUDGET_USD` 방식).
3. 위치는 도시 수준 이름만. EXIF GPS는 작업자 안에서만 읽고 오프라인 역지오코딩(GeoNames `cities15000` + alternateNames ko, CC BY 4.0, 출처 표기)으로 도시 이름으로 바꾼다. 좌표는 DB·LLM 입력·결과 JSON·로그·산출물 어디에도 남기지 않는다. 사용자가 위치 표시를 끌 수 있다(`show_place`).
4. 얼굴·번호판은 주인공을 빼고 흐림이 기본 켬이고 끌 수 있다(기존 `blur_enabled` 재사용).
5. 동행인 이름은 글에 쓰지 않는다. 사용자 메모는 기존 `prompt` 컬럼에 둔다.

## 4. 메인 추천안 (되돌릴 수 있음, 사용자 확인 대기)
| 번호 | 추천안 | 상태 |
| --- | --- | --- |
| 1 | 사진 3~20장. 영상 15~60초, `scenes` 3~20개 | 사용자 확인 대기 |
| 2 | AI 음성 없음. 배경음악 필수: 곡 파일이 없으면 렌더 실패(fail closed, 무음 영상 금지). 장면 전환 효과음 없음 | 사용자 확인 대기 |
| 3 | compose 끝에 `travel/meta.json`(사진별 `{index, taken_at, place}`, 좌표 없음)을 올리고 원본 사진을 EXIF 지운 사본(흐림 없음)으로 덮어쓴다. compose를 다시 돌리면 EXIF 대신 meta.json을 읽는다 | 사용자 확인 대기 |
| 4 | HEIC는 1차에서 받지 않는다(jpg·png·webp만, `/photo`와 같음). 위치가 없으면 메모로만 장소를 쓴다 | 사용자 확인 대기 |
| 5 | 주인공 = 사진 2장 이상에 나온 얼굴 묶음 중 가장 많이 나온 1명. 없으면 모든 얼굴을 흐린다 | 사용자 확인 대기 |
| 6 | 흐림이 켜져 있는데 얼굴·번호판 모델이 없으면 건너뛰지 않고 작업 실패(fail closed) | 사용자 확인 대기 |

추천안 2는 사진 홍보 영상의 "곡 파일이 없으면 무음으로 렌더"(`docs/design/promo-video.md` 7장)와 다르다. 여행일지에서만 실패로 본다.

## 5. 흐름
```
[/travel 업로드: 사진 + 메모 + show_place + blur] → ProjectKind travel
  → COMPOSE(payload mode:"travel", travel:{show_place, blur})
  → PROMO_RENDER(photos = clean 이름, voice:false)
  → done (영상 1편 + 글)
```
작업자 compose(travel):
1. 사진을 받고 EXIF에서 촬영 시각·GPS를 읽는다. 이미 `travel/meta.json`이 있으면 그것을 쓴다.
2. GPS → 도시 이름. `show_place=false`면 `place=null`로 버린다. 좌표 변수는 이 단계 밖으로 내보내지 않는다.
3. 촬영 시각순으로 정렬한다. 시각이 없는 사진은 업로드 순서를 지키며 뒤로 보낸다.
4. `blur=true`면 얼굴 묶기로 주인공을 정하고 나머지 얼굴과 번호판(`worker/faces/plates.py`)을 흐린다.
5. 올리는 순서: `travel/meta.json` → EXIF 없는 `clean/{n}.jpg`(n = 정렬 뒤 1..N) → 원본을 EXIF 지운 사본으로 덮어쓰기. 중간에 실패해 다시 돌아도 위치·시각을 잃지 않게 이 순서를 지킨다.
6. 흐린 clean 사진으로 구성표를 쓴다(`compose_storyboard`, travel 지시: 시간순 장면, 3~20장면, 15~60초, 음성 없음). 이미지는 기존처럼 줄여 보낸다.
7. 글: `write_travel_post`. 이미지 없이 구성표·날짜·도시 이름·메모만 넣어 `title`·`caption`·`hashtags`와 `body`(3000자 이하 일기), `sections`(날짜별, `show_place`면 "12월 3일 · 부산"처럼 도시 포함)를 쓴다. 실패하거나 누적 비용이 $0.5를 넘을 것 같으면 건너뛰고, 영상은 막지 않는다(post 없이).
8. 결과 `{storyboard, post?}`. 새 키는 없다.

백엔드:
- travel compose 완료 때 `clean/1..N.jpg`가 R2에 모두 있어야 받는다. 없으면 422(옛 작업자가 흐림 없이 처리한 결과를 막는다).
- PROMO_RENDER payload의 `photos`는 clean 이름, `voice:false`. 훅 문구 고치기 등으로 다시 만들 때도 travel이면 같게 둔다.

promo_render:
- `voice:false`면 TTS를 부르지 않고 음악만 넣는다. travel에서 곡 파일이 없으면 실패한다.
- 출력 mp4는 `-map_metadata -1`로 메타데이터를 지운다.

## 6. 개인정보 처리
- 좌표: 작업자 안 2단계에서만 산다. 도시 이름으로 바꾼 뒤 버리고, DB 컬럼·API 키·LLM 입력·결과 JSON·`meta.json`·로그·산출물(EXIF, mp4 메타데이터)에 남기지 않는다.
- 원본 EXIF: compose 뒤 원본을 EXIF 지운 사본으로 덮어쓴다. clean 사진도 EXIF가 없다.
- 위치 끄기: `show_place=false`면 도시 이름도 `meta.json`·글에 넣지 않는다.
- 얼굴·번호판: 기본 흐림, 주인공만 남긴다. 모델이 없으면 실패한다(추천안 6).
- 글: 동행인 이름을 쓰지 않는다. LLM에는 이미지를 보내지 않는다.
- 처리방침(화면 PR): 여행일지 위치 처리(도시 이름만, 좌표 미저장, 원본 EXIF 지움)와 GeoNames 출처(CC BY 4.0) 문구를 더한다.
- 기계 검사(필수 테스트)
  - 작업자 `privacy.assert_no_coords(obj, coords)`를 `run_claude` 호출 전 입력과 complete 보내기 전 결과에 건다. 걸리면 재시도 없는 실패.
  - GPS EXIF를 심은 테스트 사진으로: 좌표를 소수점 2~6자리 문자열로 만든 것이 LLM 입력·결과 JSON·`meta.json`·로그(caplog)에 없다.
  - Claude에 보낸 이미지에 EXIF가 없고, clean 사진 바이트에 `Exif`가 없고, 덮어쓴 원본에 GPS가 없고, 렌더 mp4 ffprobe 태그에 location이 없다.
  - 백엔드: ORM 컬럼·API 스키마 키에 `lat|lon|gps|coord`가 없다.

## 7. 계약 요약
정식 계약은 `docs/spec/editing-worker-contract.md`다. 작업자 PR이 문서와 스키마를 고치고, 백엔드 PR은 스키마를 고치지 않는다.
- `compose` payload: `{prompt, photos, mode?: "promo"|"travel", travel?: {show_place: bool, blur: bool}}`. `mode`가 없으면 promo.
- `promo_render` payload: 기존 + `voice?: bool`(없으면 true).
- 산출물 이름 규약: `clean/{n}.jpg`, `travel/meta.json`을 더한다.
- `docs/spec/job-results.schema.json`: travel 구성표 상한(`scenes` 3~20, 합계 15~60초).

## 8. PR 순서
A 작업자+계약(먼저 머지·배포) → B 백엔드 → C 화면(B 배포 확인 뒤 PR). 이 설계 문서(D)는 A와 같은 시기.

## 9. 통과 기준
- 작업자: 6장 기계 검사 전부, 정렬(시각 없는 사진은 뒤로), 주인공 고르기, 흐림 모델 없을 때 실패, 곡 없을 때 travel 렌더 실패, `voice:false`면 TTS를 부르지 않음, 글 실패 때 post 없이 영상 완료, 올리는 순서(meta.json → clean → 원본).
- 백엔드: travel 프로젝트 만들기 검증(사진 3~20장, 형식), clean 사진이 빠지면 422, PROMO_RENDER payload가 clean 이름·`voice:false`(다시 만들기 포함), 좌표 키 없음.
- 계약: `test_contracts.py`가 travel 구성표 상한을 검사.
- 화면: 타입 검사, 처리방침 문구.
- `scripts/check.sh` 통과.
