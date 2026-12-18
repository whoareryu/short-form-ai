# 영상으로 여행일지·브이로그 만들기

허브: [루트 CLAUDE.md](../../CLAUDE.md)

상태: 설계 (2026-12-18). 3장 사용자 결정은 확정이다. 정식 계약은 `docs/spec/editing-worker-contract.md`와 `docs/spec/job-results.schema.json`이 맞고, 작업자 PR이 먼저 고친다. 이 문서 9장은 요약이다. 사진만 쓰는 ② 단계는 `docs/design/travel-diary.md`.

## 1. 왜
②는 사진만으로 여행일지를 만든다. ③은 짧은 영상 클립을 입력으로 받는다. 엔진 하나에 모드 둘(`style: "travel" | "vlog"`)을 두어 여행일지에 클립을 섞을 수 있게 하고, 준비 중이던 브이로그 카테고리를 연다.

## 2. 목표·하지 않는 것·실패로 보는 것
- 목표
  - 클립(mp4·mov)과 사진(jpg·png·webp)을 섞은 3~20개 입력과 메모로 세로 영상 1편 + 글(Post).
  - 장면은 촬영 시각순, 장소는 도시 이름까지만.
  - 말소리 장면은 원래 소리를 남기고 배경음악을 낮춘다.
- 하지 않는 것(1차 제외)
  - STT 자막, 받아쓰기 LLM, 주인공 직접 고르기, 장면 전환 효과, HEIC.
- 실패로 보는 것
  - 좌표가 DB·LLM 입력·결과 JSON·`meta.json`·로그·산출물(clean 장면, 덮어쓴 원본, 결과 mp4 메타데이터) 어디에든 남는 것.
  - 흐림을 켰는데 흐림 없이 영상이 나오는 것.
  - 사람 이름이 글이나 자막에 나오는 것.
  - 배경음악 없는 영상.

## 3. 사용자 결정 (바꾸지 않음)
1. 원래 소리: 말소리 장면만 남긴다(원래 소리 + 배경음악 덕킹 0.25). 나머지 장면은 음악만. 토글과 DB 컬럼은 없다. 처리방침에 "다른 사람 목소리가 남을 수 있음"을 안내한다.
2. 업로드 상한: 입력 3~20개(클립 1개 이상), 클립 1개 2 GiB·180초, 합계 4 GiB·600초, 긴 변 4096, 사진 15MB, HEIC 제외.
3. ② 추천안 확정: 사진 3~20, 음성 없이 배경음악, 처리 뒤 원본 메타 지움, HEIC 제외, 주인공 = 2개 이상 입력에 나온 묶음 중 가장 많이 나온 1명.

## 4. 종류와 경로
- `ProjectKind`: `travel`(② 그대로), `travel_video`(여행일지에 클립 1개 이상), `vlog`. `DIARY_KINDS=(TRAVEL_VIDEO, VLOG)`, `INPUT_KINDS=PHOTO_KINDS+DIARY_KINDS`.
- ② 사진 여행일지(`compose → promo_render`)는 그대로 둔다. 클립이 들어오면 새 작업 종류 `diary_compose`(기한 60분) → `diary_render`(30분).
- DB 마이그레이션은 없다. kind·failure_code·job kind는 `String(20)`이고 CHECK가 없다. `photos` JSONB, `show_place`, `blur_enabled`, `prompt`를 재사용한다.
- 화면이 엔진을 고른다. `/travel`은 사진만이면 기존 `POST /projects/travel`, 클립이 섞이면 `POST /projects/diary`(style travel). `/vlog`는 새 화면(클립만 또는 클립+사진, 클립 1개 이상).

| 모드 | LLM 지시문 | 글 단락 | `show_place` 기본 | 메모 |
| --- | --- | --- | --- | --- |
| travel | 여행 | 날짜별("12월 3일 · 부산") | 켬 | 1~500자 필수 |
| vlog | 하루 기록 | 시간대별(아침·낮·저녁·밤) | 끔 | 0~500자 |

## 5. 업로드
- ②처럼 입력마다 presigned PUT(`inputs/{n}.{ext}`, ext는 mp4·mov·jpg·png·webp). 클립 형식은 `video/mp4`, `video/quicktime`(type이 비면 확장자로 정한다).
- 새 `POST /api/v1/projects/{id}/input-upload-urls`: 요청 `{names:[str] 1~20}`, 응답 `{uploads:[{name, upload_url, upload_headers}]}`. awaiting_upload 상태 INPUT_KINDS 프로젝트의 소유자만. 화면은 URL을 받은 지 20분이 넘으면 다시 받는다.
- 길이 상한을 넘으면 작업자가 `Rejected("clips_too_long")`로 끝낸다.

## 6. 흐름
```
[/travel(클립 섞임) 또는 /vlog 업로드: 입력 + 메모 + show_place + blur] → ProjectKind travel_video | vlog
  → DIARY_COMPOSE(payload {style, prompt, items:[{name, kind}], show_place, blur})
  → DIARY_RENDER(payload {storyboard, scenes:["clean/scenes/1.mp4", …]})
  → done (영상 1편 + 글)
```

### 6.1 diary_compose (`worker/runner/handlers/diary_compose.py`)
1. 사전 검사: `blur`가 참인데 얼굴·번호판 모델이 없으면 RuntimeError(fail closed). `show_place`가 참이고 GPS가 있는데 도시 표가 없으면 Retryable.
2. 받고 probe한다. 상한을 넘으면 `Rejected("clips_too_long")`.
3. 메타: `worker/media/video_meta.py`의 `read_clip_meta(path) -> (taken_at | None, (lat, lon) | None)`.
   - 시각: `com.apple.quicktime.creationdate` 우선. 없으면 `creation_time`(UTC)을 도시 시간대로 바꾼다(GeoNames timezone을 `cities.tsv` 4번째 열로 더하고, 3열 표도 읽는다). 시간대를 모르면 `CUTPICK_DEFAULT_TZ`(Asia/Seoul).
   - 위치: `location`·`com.apple.quicktime.location.ISO6709` 태그의 ISO 6709를 파싱한다. 데이터 스트림은 읽지 않는다.
   - 사진은 `read_photo_meta`. `diary/meta.json`이 있으면 그것을 쓴다. 좌표는 지역 변수와 `assert_no_coords` 목록에만 둔다.
4. 정렬: 촬영 시각 오름차순. 시각이 없는 입력은 올린 순서를 지키며 뒤로.
5. 후보: 클립마다 `read_samples`(2fps, 160px) + candidates 최대 3개. 6초 미만 클립은 통째로 1개. 전체 40개 이하. `silences()`로 말소리 구간을 찾는다(STT는 하지 않는다). 사진은 후보 1개.
6. 흐림
   - 1층: 후보 창 ±1.5초를 5fps로 훑고 PlateTracks. 클립 트랙과 사진 얼굴을 함께 묶는다. 주인공은 `pick_protagonist`(`sanitize.py`): 2개 이상 입력에 나온 묶음 중 (입력 수, 나온 초)가 가장 큰 1명, 없으면 모두 흐림. `blur_photos`에 `keep` 인자.
   - 2층: 최종 구간(60초 이하)은 `render_blurred`가 모든 프레임을 YuNet으로 다시 검출한다(`detect_each_frame`). 주인공 보간 상자와 IoU 0.3 이상이 아닌 검출은 모두 흐린다(트랙 보간 + HOLD 0.3초 합집합). 번호판은 5fps 트랙 + 보간 + HOLD.
7. 구성표 LLM(`worker/llm/diary.py` `compose_diary`)
   - 입력: 흐린 대표 프레임(긴 변 512, 새 JPEG)과 `{candidate, item, date, part_of_day, place, seconds, speech}`, 메모. 소리와 받아쓰기는 보내지 않는다.
   - 출력: `{hook_title, scenes:[{candidate, caption, caption_at}], end_card, music}`.
   - 작업자가 (item, start, end)로 바꾸고, 경계를 무음 경계 ±1초에 맞추고, 합계를 15~60초로 결정론적으로 맞춘다.
   - 지시: 사람 이름 금지, 사실만, 입말, 이모지·과장 금지. 모든 호출은 `guard_runner`.
8. 소리: 장면의 말소리 비율이 0.5 이상이면 `"original"`(원래 소리 + 음악 덕킹 0.25), 아니면 `"music"`. 배경음악은 항상 깔고 곡이 없으면 실패한다. 전환 효과음은 없다.
9. clean 장면 `clean/scenes/{k}.mp4`: 클립은 `render_short`(cuts 하나, 자막·훅 없음, blur 트랙)로 1080×1920 30fps CFR SDR, AAC 48k. 가로 영상은 `reframe_keys` 또는 흐린 배경. 사진은 흐린 clean jpg → promo zoompan mp4(무음 트랙).
10. 올리는 순서: `diary/meta.json`(`{"version":1,"items":[{index, kind:"clip"|"photo", taken_at, place, duration?}]}`, 좌표 없음) → `clean/scenes/*` → 원본 `inputs/*`를 메타 지운 사본으로 덮어쓰기. 클립은 `-map 0:v:0 -map 0:a:0? -c copy -map_metadata -1 -map_chapters -1`(회전 유지), 사진은 `strip_copy`.
11. 글: `caption.py` `write_diary_post(style, memo, storyboard, info)`. `JOB_BUDGET_USD` 0.5를 함께 쓴다. 실패하거나 넘으면 글 없이 완료한다. `assert_no_coords`를 건다.
12. 결과 `{storyboard, post?}`.

### 6.2 diary_render (`worker/runner/handlers/diary_render.py`, `worker/render/diary.py`)
- 장면을 하드컷으로 잇는다. 첫 장면 앞 min(2.0, 길이)초에 훅 띠, 이후 장면에 캡션(reelstyle). 끝 카드는 마지막 프레임 tpad clone + boxblur 위에 둔다.
- 소리: 장면의 `sound`에 따라 원래 소리를 켜고 끈다. 음악은 사이드체인 DUCK, −16 LUFS.
- 출력은 `-map_metadata -1 -map_chapters -1`, 영상·소리 스트림을 하나씩만 map한다.
- 결과 `{outputs:[{short_id:"diary-1", output_name:"shorts/diary-1.mp4", duration}]}`.

`/video` 렌더의 `-map_metadata -1` 누락은 별도 핫픽스 PR에서 다룬다.

## 7. 백엔드
- statuses: `ProjectKind` `TRAVEL_VIDEO`·`VLOG`, `DIARY_KINDS`, `INPUT_KINDS`. `JobKind` `DIARY_COMPOSE`·`DIARY_RENDER`. `FailureCode` `CLIPS_TOO_LONG`("영상이 너무 길어요. 클립은 3분, 합계 10분 이하로 올려 주세요", `_FINAL_FAILURES`).
- `photo.py`: `CLIP_TYPES={"video/mp4":"mp4","video/quicktime":"mov"}`.
- Project 엔티티: `create_diary(style, prompt, items, max_photo_bytes, max_clip_bytes, max_total_bytes, show_place, blur_enabled)`. `DIARY_ITEMS=(3, 20)`, 클립 1개 이상, vlog는 메모 0자 허용. `_STAGE_STATUS`에 `DIARY_COMPOSE: PLANNING`, `DIARY_RENDER: RENDERING`. `mark_photos_uploaded`·`start_composing`은 INPUT_KINDS.
- `_shared.py`: `diary_compose_payload` `{style, prompt, items:[{name, kind}], show_place, blur}`, `diary_render_payload` `{storyboard, scenes:[…]}`, `clean_scene_names(n)`.
- project_use_cases: `CreateDiaryProjectService`, `IssueInputUploadUrlsService`. CompleteUpload는 diary면 DIARY_COMPOSE를 큐에 넣는다. 훅 제목 고치기는 diary면 DIARY_RENDER, 자막 스타일 고치기는 diary면 409.
- worker_use_cases
  - `_record_diary_compose`: `DiaryComposeResult` 파싱, `validate_diary_storyboard`(item ≤ 입력 수, 장면 순서대로 item 비감소, 장면 1.5~8초, 합계 15~60초). `diary/meta.json`과 `clean/scenes/1..S.mp4`를 head로 확인하고 없으면 422. Short(`diary-1`)를 만든다.
  - `_record_diary_render`: `_apply_render(allow_duration=True)`.
  - fail reason에 `clips_too_long`.
- `storyboard.py`: `DiaryScene{item ≥ 1, start ≥ 0, end, caption ≤ 60, caption_at, sound: "original"|"music", motion: enum|null}`, `DiaryStoryboard{hook_title 1~40, scenes 3~20, end_card, music}`. 길이 = Σ(end − start) + `end_card.seconds`.
- `job_results`: `DiaryComposeResult`. settings: `max_clip_bytes` 2 GiB, `max_diary_total_bytes` 4 GiB.
- API
  - `POST /api/v1/projects/diary` `{style, prompt 0~500, items[PhotoRequest] 3~20, show_place, blur=true}`(extra=forbid) → `CreatedPhotoProjectResponse`.
  - `POST /api/v1/projects/{id}/input-upload-urls`(5장).
  - 이름 enum을 늘린다. admin `_tables.py` PHOTO_KINDS에 `travel_video`·`vlog`.

## 8. 화면
- 새 `components/screens/DiaryScreen.tsx`(mode travel|vlog): 사진·클립 섞어 고르기, 클립 미리보기·길이, 위치 토글(travel 켬, vlog 끔), 흐리기 토글(켬), 클립별 진행률, 실패한 항목만 다시 올리기. 새 `app/vlog/page.tsx`.
- `/travel`은 DiaryScreen mode travel을 쓴다(사진만이면 `createTravelProject`). PhotoPromoScreen은 `/photo` 전용.
- `photoCheck.ts` 입력 검사에 클립 한도, `lib/useMediaDuration.ts`, HEIC 거절 안내("설정 > 카메라 > 포맷 > 높은 호환성").
- `contracts/editing.ts`, `lib/editing.ts`(`createDiaryProject`, `issueInputUploadUrls`), `lib/flow.ts`(`fromInputs`, `DIARY_STAGES`), Processing·Result·Failed·UploadIncomplete 문구와 경로.
- `categories.ts`: vlog를 ready로, href `/vlog`, cta "브이로그 만들기". travel 입력 "여행 사진·짧은 영상 3~20개와 짧은 메모".

## 9. 개인정보 처리
- 좌표: 작업자 안에서만 도시 이름으로 바꾸고 어디에도 남기지 않는다. 처리 뒤 원본 클립·사진은 메타 지운 사본으로 덮어쓴다.
- Anthropic에는 흐린 대표 프레임·메모·날짜·시간대·도시 이름만 보낸다. 소리·받아쓰기는 보내지 않는다.
- 처리방침(화면 PR): 영상 클립(이름·형식·크기·길이), 촬영 날짜·시각, 도시 이름(좌표 없음), 브이로그 위치 기본 끔, 결과 영상에 다른 사람 목소리가 남을 수 있음(말소리 장면). 보관 14일, GeoNames 출처는 그대로, 시행일 줄을 더한다.

## 10. 계약 요약
정식 계약은 `docs/spec/editing-worker-contract.md`와 `docs/spec/job-results.schema.json`(`$defs/diary_storyboard`, diary_compose)이다. 작업자 PR이 고치고 백엔드 `test_contracts.py`가 비교한다.
- 작업 종류: `diary_compose`, `diary_render`.
- 산출물 이름: `diary/meta.json`, `clean/scenes/{k}.mp4`, `shorts/diary-1.mp4`.

## 11. PR 순서
D 문서(이 문서) → A 작업자(6장, geo 시간대 열, `docs/spec/*`, 작업자 폴더 문서)와 B 백엔드(7장) 병렬 개발, 머지는 A → B → C 화면(8·9장, B 배포 뒤). 배포 순서도 작업자 → 백엔드 → 화면이다. 옛 작업자는 새 작업 종류를 claim하지 않는다.

## 12. 통과 기준
- 작업자
  - 좌표: location·ISO6709 태그를 심은 mov로 LLM 입력·결과 JSON·`meta.json`·caplog·clean 장면·덮어쓴 원본·결과 mp4의 ffprobe JSON과 원 바이트에 좌표가 없다. 덮어쓴 원본에 데이터 스트림이 없고 회전이 유지된다.
  - 흐림: 얼굴·번호판 모델이 각각 없을 때 업로드 0건으로 실패. 1층이 놓친 얼굴을 프레임별 검출이 흐린다. 주인공 상자 안은 흐리지 않는다. 주인공 규칙.
  - 메타 우선순위·시간대·순서, 올리는 순서, 181초·601초 입력은 Rejected.
  - 곡이 없으면 렌더 실패, sound 판정, music 장면은 원래 소리가 꺼짐, 글이 실패해도 완료, 스키마 경계값 계약 테스트.
- 백엔드: 만들기 검증(개수·클립 1개 이상·형식·크기 3종·메모 규칙), clean 장면·`meta.json`이 빠지면 422, item 순서·길이 위반 422, 훅 재렌더 payload, URL 재발급 상태·소유자, `clips_too_long` 재시도 불가, ORM·API 키에 `lat|lon|gps|coord` 없음, 아키텍처 테스트, `test_contracts.py`.
- 화면: 타입 검사, 처리방침 문구.
- `scripts/check.sh` 통과.
