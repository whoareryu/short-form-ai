# 계약: editing 작업자 API와 EDL v0

허브: [루트 CLAUDE.md](../../CLAUDE.md)

> GPU 작업자와 API 서버가 지키는 계약이다. 기계가 읽는 원본은 `docs/spec/edl.schema.json`과 `docs/spec/job-results.schema.json`(JSON Schema draft 2020-12)이고, 백엔드 pydantic 모델(`backend/apps/editing/app/dtos/edl.py`, `job_results.py`)은 이 스키마에 손으로 맞춘다. `backend/tests/pure/editing/test_contracts.py`가 두 쪽의 키와 경계값(`minimum`·`maximum`·`exclusiveMinimum`·`minLength`·`maxLength`·`minItems`·`maxItems`·`enum`)이 같은지 검사하고, 작업자 구성표 검사(`worker/llm/compose.py`)는 `worker/tests/test_compose_contract.py`가 같은 스키마와 비교한다. 비교에서 뺀 항목과 이유는 `test_contracts.py`의 `BOUND_EXCEPTIONS`에 있다. 서버 내부 설계는 `docs/design/backend-editing.md`에 있다.

## 1. 공통

- 모든 경로는 `/api/v1/internal/jobs` 아래이고 `X-Worker-Token` 헤더가 필요하다(없거나 다르면 401).
- 시간 값은 초 단위 실수다. 수는 유한해야 하고(`NaN`, `Infinity` 금지) 문자열에 NUL(U+0000)이 있으면 안 된다.
- 수와 불리언은 JSON 타입 그대로 보낸다. `"10"`, `true`를 수로, `1`·`"yes"`를 불리언으로 바꿔 받지 않는다(정수는 실수 자리에 쓸 수 있다).
- 결과·요청 객체는 정의되지 않은 키를 거부한다. 그래서 선택 키를 새로 더할 때는 백엔드를 먼저 배포한다(옛 백엔드는 새 키가 든 complete를 422로 거절하고, 작업자는 그 작업을 다시 시도하지 않는 실패로 보고한다).
- 오류 본문은 `{"error": 오류 이름, "detail": 설명}`이다. 404 `JobNotFound`, 409 `LeaseLost`·`InvalidStateTransition`, 422 `InvalidJobResult`·`InvalidArtifactName`·`InvalidValue`·`ValidationError`(요청 형식, `kinds`의 알 수 없는 값 포함), 401·413 `HTTPError`, 503 `StorageUnavailable`, 500 `InternalError`.
- 요청 본문은 16MiB(`MAX_INTERNAL_REQUEST_BYTES`) 이하다. 이 상한은 `X-Worker-Token`이 맞을 때만 쓰고, 아니면 공개 API 상한(1MiB)이 먼저 걸려 413이 될 수 있다.
- `worker_id`는 작업자 프로세스마다 고유해야 한다(예: 호스트명 + 프로세스 id + 시작 시각). 재시작한 프로세스가 같은 id를 쓰면 이전 시도의 늦은 요청을 구분하지 못한다.

## 2. 작업 흐름

| 단계 | 요청 | 응답 |
| --- | --- | --- |
| 받기 | `POST /claim` `{worker_id, kinds?}` | 200 `{job_id, project_id, kind, attempt, payload, source_url, lease_expires_at}` / 204 받을 작업 없음 |
| 리스 연장 | `POST /{job_id}/heartbeat` `{worker_id}` | 200 `{job_id, lease_expires_at, source_url}` |
| 산출물 URL | `POST /{job_id}/artifact-urls` `{worker_id, put: [이름], get: [이름]}`(합계 50개 이하) | 200 `{put: {이름: URL}, get: {이름: URL}}` |
| 완료 | `POST /{job_id}/complete` `{worker_id, result}` | 204 |
| 실패 | `POST /{job_id}/fail` `{worker_id, error(1~2000자), retryable=false, reason?}` | 204 |

- `source_url`은 원본 영상의 presigned GET URL이다. 만료되기 전에 heartbeat로 새 URL을 받는다.
- heartbeat 중 저장소 장애로 URL을 발급하지 못해도 리스는 연장되고 `source_url`은 `null`이다. 이때 작업자는 이전 URL을 계속 쓴다.
- 리스: heartbeat·complete·fail·artifact-urls는 작업이 running이고 `worker_id`가 같으면 허용한다. 리스가 만료됐어도 다른 작업자가 아직 가져가지 않았다면 허용한다. 그 밖에는 409 `LeaseLost`이고 `detail`에 현재 작업 상태가 들어간다.
- 같은 작업자가 이미 성공한 작업에 complete를 다시 보내면 아무것도 바꾸지 않고 204다(응답을 못 받았을 때 재전송해도 안전하다). 본문은 비교하지 않으며 첫 결과만 반영된다.
- 실패 사유 `reason`(선택): 작업자가 입력 자체를 받을 수 없다고 판단했을 때만 보낸다. 값은 `source_too_long`(preprocess가 probe한 원본 길이가 `MAX_SOURCE_SECONDS` 3600초(60분)를 넘음, 상수는 `worker/runner/handlers/preprocess.py`)과 `clips_too_long`(diary_compose가 probe한 클립 하나가 180초를 넘거나 클립 길이 합이 600초를 넘음, 상수는 `worker/runner/handlers/diary_compose.py`, 2026-12-18 추가)이다. `reason`이 있으면 `retryable`과 상관없이 작업을 재시도하지 않고 프로젝트를 그 사유(`failure_code`)로 실패시킨다. 이 실패는 사용자가 다시 시도할 수 없다(`retries_left` 0, `POST /retry` 409). 다른 값은 422 `ValidationError`. 사유가 없으면 키를 빼고 보낸다.
- 재시도: `retryable=true`이고 시도가 남았으면 작업은 `retry_backoff_seconds(기본 30) × 시도 횟수`초 뒤에 다시 받을 수 있다. 아니면 작업과 프로젝트가 실패한다. 오류 원문은 작업에만 남고 사용자에게는 보이지 않는다.
- 리스가 만료되고 시도가 소진된 작업은 claim이나 프로젝트 조회 때 실패로 정리된다.
- 대기 기한: 받을 수 있게 된 뒤(`available_at`) `job_queue_timeout_seconds`(기본 7200초) 안에 아무 작업자도 받지 않은 queued 작업은 claim이나 프로젝트 조회 때 실패로 정리되고(작업 오류 `queue timeout`) 프로젝트는 `worker_unavailable`로 실패한다. 단 작업자가 살아 있으면(최근 `worker_alive_seconds`(기본 600초) 안에 어떤 작업이든 claim됐거나 리스가 남은 running 작업이 있으면) 줄이 밀린 것이라 정리하지 않는다. 그래서 작업자는 긴 작업 동안 heartbeat를 계속 보내야 한다. 사용자는 다시 시도할 수 있고 이 다시 시도는 횟수를 쓰지 않는다.
- claim은 작업의 `claimed_at`을 남긴다. 공개 `GET /health`는 `{status, worker_last_claimed_at}`으로 모든 작업 중 가장 늦은 claim 시각(없으면 `null`)만 알린다.

## 3. 작업 종류별 payload (claim 응답)

payload는 작업을 만들 때의 스냅숏이다. 같은 작업을 다시 받아도 바뀌지 않는다.

| kind | payload |
| --- | --- |
| `preprocess` | `{}` |
| `analyze` | `{media_kind: "speech" \| "silent", protagonist_person_ids: [person_id], protagonist_track_ids: [track_id], blur_enabled: bool}` |
| `plan` | `{media_kind, transcript: [{segment_id, start, end, text}], end_card: {channel_name: string \| null, video_url: string \| null}, protagonist_person_ids: [person_id], protagonist_track_ids: [track_id], reframe_enabled: bool, prompt?: string}` |
| `render` | `{protagonist_person_ids: [person_id], protagonist_track_ids: [track_id], blur_enabled, shorts: [{short_id, index, title, style, start, end, edl}]}` |
| `compose` | `{prompt: string, photos: ["inputs/1.jpg", …], mode?: "promo" \| "travel", travel?: {show_place: bool, blur: bool}}` |
| `promo_render` | `{storyboard: Storyboard, photos: ["inputs/1.jpg", …], voice?: bool}` |
| `diary_compose` | `{style: "travel" \| "vlog", prompt: string, items: [{name: "inputs/1.mov", kind: "clip" \| "photo"}], show_place: bool, blur: bool}` |
| `diary_render` | `{storyboard: DiaryStoryboard, scenes: ["clean/scenes/1.mp4", …]}` |

- `plan`의 `end_card`는 사용자가 자막 확정 때 적은 마지막 안내 화면 입력이다. 채널 이름(30자 이하, 이모지 없음)과 영상 링크(200자 이하, `http://`·`https://`만)이고, 입력이 없으면 둘 다 `null`이다.
- `plan`의 `protagonist_person_ids`·`reframe_enabled`는 리프레이밍(주인공 얼굴을 따라 9:16으로 자르기)에 쓴다. `reframe_enabled`가 참이고 주인공이 있으며 숏폼이 조건에 맞을 때만 작업자가 EDL `reframe`을 채운다(`docs/design/worker-reframe.md` 2.1).
- `protagonist_person_ids`는 0~20개다. 여러 개면 사용자가 "같은 사람"으로 합친 인물 군집이다(주인공 선택에서 여러 개를 고르거나, 인물 선택 화면에서 합친 인물을 고른 경우. 백엔드가 preprocess 결과의 원래 person_id로 펼쳐 보낸다). 두 목록이 모두 비면 주인공이 없고 모든 얼굴이 블러 대상이다.
- `protagonist_track_ids`는 `analysis/faces.json`의 `track_id` 목록이다(2026-12-17 추가, 인물 나누기). 사용자가 인물 선택 화면에서 한 인물의 트랙 일부를 떼어 낸 경우, 그 인물(남은 쪽)과 떼어 만든 인물을 주인공으로 고르면 person_id가 아니라 지금 트랙 id로 보낸다. 트랙을 떼어 낸 인물의 person_id는 `protagonist_person_ids`에 넣지 않는다. 나누지 않았으면 빈 목록이다.
- 주인공 판정(블러를 하지 않고 리프레이밍이 따라갈 트랙): `track.person_id ∈ protagonist_person_ids` 또는 `track.track_id ∈ protagonist_track_ids` 또는 `track.near_person_id ∈ protagonist_person_ids`. 그 밖의 트랙은 모두 블러 대상이다. `near_person_id`는 `protagonist_person_ids`와만 비교한다(트랙을 떼어 낸 인물의 `near_person_id` 트랙은 어느 쪽 얼굴인지 모르므로 흐린다).
- 하위 호환: 키가 없는 예전 payload(재시도는 마지막 작업의 payload를 그대로 쓴다)는 `protagonist_track_ids`를 빈 목록으로 읽는다. 이 키를 모르는 예전 작업자는 나눈 인물의 트랙을 주인공으로 보지 않아 흐린다(낯선 얼굴이 드러나는 쪽으로는 틀리지 않는다).
- `compose`의 `mode`(2026-12-18 추가, 여행일지): 없으면 `"promo"`(사진 홍보 영상, 지금과 같다). `"travel"`이면 여행일지다. 사진은 3~20장(jpg·png·webp)이고 `prompt`는 사용자 여행 메모다. `travel` 키가 없거나 그 안의 키가 없으면 `show_place`는 거짓, `blur`는 참으로 읽는다. `travel.show_place`가 참이면 사진 GPS를 작업자 안에서 오프라인으로 도시 이름(GeoNames cities15000, ko 이름)으로만 바꿔 쓰고, 거짓이면 장소를 쓰지 않는다. 참인데 작업자에 도시 표가 없으면 원본을 덮어쓰기 전에 재시도할 수 있는 실패(`retryable=true`)로 멈춘다(덮어쓴 원본에는 GPS가 없어 나중에 장소를 붙일 수 없다). `travel.blur`가 참(없으면 참)이면 주인공(사진 2장 이상에 나온 얼굴 묶음 중 가장 많이 나온 1명, 없으면 없음)을 뺀 얼굴과 번호판을 흐린다. 흐림이 켜져 있는데 얼굴·번호판 모델이 없으면 흐림을 건너뛰지 않고 실패한다(재시도 없음). 처리 순서와 산출물은 5장, 결과는 4장.
- 여행일지 좌표 규칙: EXIF GPS 좌표는 작업자 안에서만 읽는다. 결과 JSON, 산출물(`travel/meta.json`, `clean/*`, 덮어쓴 원본, 영상 메타데이터), 로그, LLM 입력 어디에도 남기지 않는다. 작업자는 LLM을 부르기 전 입력과 complete 전 결과에서 좌표를 소수점 2~6자리로 쓴 문자열을 찾고(`worker/media/privacy.py`), 있으면 재시도 없는 실패로 보고한다.
- `promo_render`의 `voice`(2026-12-18 추가): 없으면 참. 거짓이면(여행일지) AI 음성을 넣지 않고 배경음악만 넣는다. 이때 배경음악 파일이 없으면 무음 영상을 내지 않고 실패한다. 여행일지의 `photos`는 `clean/{n}.jpg` 이름이다. 모든 `promo_render` 출력 mp4는 입력 메타데이터를 옮기지 않는다(`-map_metadata -1`).
- 하위 호환: `mode`·`travel`·`voice`를 모르는 옛 작업자는 여행일지를 홍보 영상처럼 처리한다(흐림·EXIF 지우기 없음). 그래서 백엔드는 travel compose 완료 때 `clean/1.jpg`~`clean/{N}.jpg`가 저장소에 모두 있어야 받는다(없으면 422). 작업자를 먼저 배포한다.
- `diary_compose`(2026-12-18 추가, 영상 여행일지·브이로그): 입력 3~20개(클립 1개 이상). 클립은 mp4·mov, 사진은 jpg·png·webp이고 `items` 순서가 올린 번호(1부터)다. `prompt`는 메모(travel은 1~500자, vlog는 0~500자, 검사는 백엔드)다. `show_place`가 없으면 거짓, `blur`가 없으면 참으로 읽는다. 작업자는 클립을 받아 probe한 뒤 클립 하나가 180초를 넘거나 클립 길이 합이 600초를 넘으면 `reason: "clips_too_long"`으로 실패한다(재시도 없음). 클립 화면 긴 변이 4096px를 넘어도 재시도 없는 실패다. 흐림이 켜져 있는데 얼굴·번호판 모델이 없으면 실패하고(재시도 없음), `show_place`가 참이고 위치가 있는데 도시 표가 없으면 원본을 덮어쓰기 전에 재시도할 수 있는 실패로 멈춘다(여행일지 사진과 같다). 처리 순서와 산출물은 5장, 결과는 4장. 이 종류는 새 작업자만 claim한다(옛 작업자는 처리기가 없어 `kinds`에 넣지 않는다).
- 영상 위치·시각: 클립의 촬영 시각은 컨테이너 태그 `com.apple.quicktime.creationdate`(현지 시각)를 먼저 쓰고, 없으면 `creation_time`(UTC)을 위치 도시의 시간대(GeoNames 표의 시간대 열)로, 시간대를 모르면 작업자 `CUTPICK_DEFAULT_TZ`(기본 Asia/Seoul)로 바꾼다. 위치는 `location`·`com.apple.quicktime.location.ISO6709` 태그(ISO 6709)만 읽고 위치 데이터 스트림은 읽지 않는다. 좌표 규칙은 여행일지 사진과 같다(결과 JSON, 산출물, 로그, LLM 입력 어디에도 남기지 않는다). Claude에는 흐린 대표 프레임(긴 변 512)과 메모·날짜·시간대·도시 이름·장면 길이·말소리 여부만 보내고 소리·받아쓰기는 보내지 않는다.
- `diary_render`(2026-12-18 추가): `scenes`는 구성표 장면마다 하나씩 같은 순서의 `clean/scenes/{k}.mp4`다. 장면을 하드컷으로 잇고 첫 장면 위 min(2초, 길이) 동안 훅 문구, 장면 문구, 마지막 프레임을 늘려 흐린 위에 끝 카드(`end_card.seconds`)를 얹는다. 장면 `sound`가 `original`이면 원래 소리를 켜고 배경음악을 줄이며(0.25배와 원래 소리 기준 사이드체인), `music`이면 원래 소리를 끈다. 배경음악은 늘 깔고 곡 파일이 없으면 실패한다(무음 영상 금지). 전체 −16 LUFS. 출력 mp4는 메타데이터·챕터를 옮기지 않는다(`-map_metadata -1 -map_chapters -1`). 훅 제목을 고쳐 다시 만들 때도 같은 종류로 같은 `shorts/diary-1.mp4`를 덮어쓴다.
- `plan`의 `prompt`(2026-12-18 추가, 지시 문장으로 숏폼 만들기): 사용자가 긴 영상을 올릴 때 적은 숏폼 지시 문장이다(예: "웃긴 장면만 30초로"). 앞뒤 공백을 뗀 1~500자이고, 지시가 없으면 키가 없다(지금 payload와 같다). 작업자는 `payload.get("prompt")`로 읽어 없으면 `null`(지시 없음)로 다룬다. 구간 나누기·장면 고르기 프롬프트에만 데이터로 감싸 넣고(`docs/design/prompt-shorts.md` 3장), 원문을 로그에 쓰지 않는다. analyze·render payload에는 넣지 않는다.
- 하위 호환: 이 키를 모르는 옛 작업자는 무시하고 지금처럼 고른다(실패하지 않는다). 재시도는 마지막 작업 payload를 그대로 쓰므로 키가 없는 옛 payload도 지시 없음으로 읽는다.
- `transcript[].text`가 빈 문자열이면 사용자가 그 세그먼트의 자막을 지운 것이다. 세그먼트(시간 구간)는 남는다.
- `transcript`에는 사용자가 고친 텍스트가 그대로 들어간다. LLM에 넣을 때 프롬프트 인젝션 방어는 작업자 책임이다.
- `render`의 `edl`은 plan 결과를 EDL 스키마로 검증하고 기본값을 채운 것이다.
- `render`의 `shorts`는 일부 숏폼만 담을 수 있다. 사용자가 훅 제목을 고치거나 자막 스타일(`style`)을 바꾸면 그 숏폼 하나만 담아 다시 보낸다(같은 `shorts/{short_id}.mp4`로 덮어쓴다). 새 제목·스타일은 payload(`edl.hook_title`, `style`)에만 있고 complete가 받아들여질 때 프로젝트에 반영된다. 재렌더가 fail·리스 만료·대기 기한으로 끝나면 프로젝트는 예전 출력·제목·스타일 그대로 done으로 돌아간다. 그래서 작업자는 재렌더 결과를 complete 직전에 올려야 한다(올린 뒤 complete가 거부되면 저장소 파일만 새 제목·스타일이 된다).

## 4. 작업 종류별 결과 (complete의 `result`)

형식은 `docs/spec/job-results.schema.json`의 `$defs`(`preprocess`, `analyze`, `plan`, `render`, `compose`, `diary_compose`)를 따른다.

| kind | result | 스키마 밖의 규칙 |
| --- | --- | --- |
| `preprocess` | `{media_kind, persons: [{person_id, thumbnail_name, tracks?: [{track_id, thumbnail_name \| null}]}]}` | person_id 중복 금지. 모든 `thumbnail_name`(트랙 썸네일 포함)이 저장소에 있어야 한다. `tracks` 규칙은 아래 |
| `analyze` | `{transcript: [{segment_id, start, end, text}]}`(기본 빈 목록) | silent면 빈 목록. segment_id 중복 금지. `0 <= start < end` |
| `plan` | `{shorts: [{short_id, title, style, start, end, edl, post?}], prompt_note?: {status, note}}` | 1~5개(`max_shorts`), 숏폼마다 출력 길이(`edl.cuts` 길이 합) `<= 180`초(`max_short_seconds`). `start`~`end`는 원본에서 컷이 걸친 범위라 이보다 길 수 있다(무음 영상은 원본 곳곳의 장면을 이어 붙인다). short_id 중복 금지. 배열 순서가 index다 |
| `render` | `{outputs: [{short_id, output_name, duration?}]}` | 출력의 short_id 집합이 payload `shorts`의 short_id 집합과 정확히 같아야 한다(빠지거나, 남거나, 중복이면 422). 모든 `output_name`이 저장소에 있어야 한다. `duration`은 `render`에서 보내면 422이고 `promo_render`만 보낸다(0 초과 60 이하, 초). 있으면 그 숏폼의 `end`를 `start + duration`으로 바꾼다 |
| `compose` | `{storyboard: {hook_title, scenes: [{photo, motion, caption, caption_at, seconds}], end_card: {title, cta, seconds?}, music}, post?}` | 사진 번호는 1~payload `photos` 수, 모든 사진이 한 번 이상. 장면 `caption` 60자 이하, 장면 `seconds` 2~8, `end_card.seconds` 2.5~5(없으면 2.5). 훅 1.5초 + 장면 합 + `end_card.seconds`가 15~30초. 여행일지(`mode: "travel"`)는 키가 같고 `$defs/travel_storyboard` 규칙(장면 3~20개, 15~60초)을 따르며, 사진 번호는 `clean/{n}.jpg`의 n(촬영 시각순)이라 장면 순서대로 줄지 않는다. 여행일지 `post`는 `body`(일기 본문)와 `sections`(날짜별 단락, 촬영 날짜가 없으면 null)를 채운다. 새 키는 없다 |
| `promo_render` | `render`와 같은 형식, `{outputs: [{short_id: "promo-1", output_name: "shorts/promo-1.mp4", duration: 18.4}]}` | `output_name`이 저장소에 있어야 한다. 음성을 넣어 영상 길이가 구성표 계산과 달라지면 `duration`(실제 길이, 초)을 보낸다 |
| `diary_compose` | `{storyboard: {hook_title, scenes: [{item, start, end, caption, caption_at, sound, motion?}], end_card: {title, cta, seconds?}, music}, post?}` | `$defs/diary_storyboard`. `item`은 촬영 시각순 입력 번호(1~입력 수)이고 장면 순서대로 줄지 않는다. 클립 장면의 `start`·`end`는 그 클립 안의 초, 사진 장면은 0~장면 길이. 장면 길이 1.5~8초, 장면 3~20개, 장면 길이 합 + `end_card.seconds`(없으면 2.5)가 15~60초. `sound`는 `original`(말소리 비율 0.5 이상인 클립 장면) 또는 `music`. `motion`은 사진 장면만 값이 있다(클립은 null이거나 키 없음). complete 전에 `diary/meta.json`과 `clean/scenes/1.mp4`~`clean/scenes/{장면 수}.mp4`가 저장소에 있어야 한다. `post`는 여행일지와 같은 일기 글이고 `sections`는 travel이 날짜별("12월 3일 · 부산"), vlog가 시간대별(아침·낮·저녁·밤)이다 |
| `diary_render` | `render`와 같은 형식, `{outputs: [{short_id: "diary-1", output_name: "shorts/diary-1.mp4", duration: 42.5}]}` | `output_name`이 저장소에 있어야 한다. `duration`은 장면 길이 합 + 끝 카드 초 |

`preprocess`의 `tracks`(선택 키, 2026-12-17 추가, 인물 나누기):
- 그 인물로 묶인 `analysis/faces.json` 트랙 전부다(`person_id`가 그 인물인 트랙, 또렷한 얼굴 없이 약한 임베딩으로 붙은 트랙 포함). `track_id`는 faces.json의 것과 같다. `person_id`가 null인 트랙(`near_person_id`만 있는 트랙 포함)은 넣지 않는다.
- `thumbnail_name`은 그 트랙의 가장 큰 또렷한 얼굴(`tracks/{track_id}.jpg`)이고, 또렷한 얼굴이 없는 트랙은 `null`(키는 적는다). 인물마다 썸네일이 있는 트랙이 하나 이상이어야 한다. 순서는 썸네일 얼굴이 큰 트랙부터를 권한다(트랙을 떼어 낸 인물은 남은 첫 썸네일 트랙의 얼굴을 대표로 보인다).
- 모든 인물에 있거나 모두 없다. `track_id`는 인물을 건너 결과 안에서 중복 금지. 트랙은 모두 2000개 이하, 그중 썸네일이 있는 트랙은 40개 이하다(백엔드가 complete 중 프로젝트 행을 잠근 채 썸네일마다 저장소를 확인하므로 작게 둔다). 넘으면 작업자가 인물마다 썸네일 트랙 하나를 먼저 남기고, 나머지는 나온 시간이 긴 트랙부터 채우며 그 밖은 `null`로 둔다. 썸네일이 `null`인 트랙도 나눌 수는 있지만 화면에 얼굴을 보여 줄 수 없다.
- 없으면(예전 작업자) 지금처럼 동작하고, 인물 선택 화면에서 인물을 나눌 수만 없다(409 `TracksUnavailable`). 인물이 0명인 결과는 나눌 트랙이 없어 422 `UnknownTrack`이다.
- **배포 순서**: 백엔드를 먼저 배포하고, `tracks`를 보내는 작업자는 그 뒤에 내보낸다. 예전 백엔드는 `tracks` 키가 든 preprocess complete를 422로 거부하고, 작업자는 그 작업을 다시 시도하지 않는 실패로 보고한다(1장). `protagonist_track_ids`를 읽는 작업자는 예전 백엔드와도 동작한다(키가 없으면 빈 목록).

규칙을 어기거나 산출물이 없으면 422 `InvalidJobResult`이고 작업은 running으로 남는다(고쳐서 다시 complete하거나 fail한다).

`plan`의 숏폼마다(`shorts[].post`)와 `compose`의 최상위(`post`)는 숏폼과 함께 내는 글을 선택 키로 받는다(2026-12-18 추가, 스키마 `$defs/post`).
- 형식: `{title: 1~40자, caption: 1~300자, hashtags: [1~30자] 10개 이하, body?: 1~3000자 | null, sections?: [{heading: 1~40자, text: 1~1000자}] 1~10개 | null}`. 제목·캡션·소제목·단락은 공백만이면 안 되고, 모든 문자열에 NUL 금지. `body`·`sections`는 긴 글(일기)에만 쓰고 숏폼·홍보 글은 null이나 키 없이 보낸다.
- 해시태그는 `#` 없이 보낸다(`["말차", "성수카페"]`). 공백·`#`·제어 문자(유니코드 Cc: U+0000~001F, U+007F~009F)를 넣을 수 없다. 합성 이모지를 잇는 ZWJ(U+200D) 같은 서식 문자는 된다. 화면이 보여 줄 때 `#`을 붙인다.
- 형식이 틀린 글은 백엔드가 그 글만 버리고(경고 로그, 받은 원문은 남기지 않는다) 작업은 그대로 완료한다. 글은 덤이라 영상 결과를 막지 않는다. 그래서 글이 틀려도 422가 나지 않으니 작업자가 먼저 검사한다.
- 백엔드는 받은 글을 `Short.post`(`editing_projects.shorts` JSONB의 `post` 키)에 저장한다. 키가 없으면(옛 작업자) 글 없음이다.
- 하위 호환: 옛 작업자가 키 없이 보내도 새 백엔드는 받는다. 새 작업자가 옛 백엔드에 `post`를 보내면 모르는 키라 422로 거절되므로 백엔드를 먼저 배포한다(1장).

`plan`의 최상위 `prompt_note`(선택 키, 2026-12-18 추가, 스키마 `$defs/prompt_note`)는 지시 문장을 얼마나 따랐는지 알린다.
- 형식: `{status: "followed" | "partial" | "unmet", note: 1~200자}`. `followed`는 지시대로 골랐다, `partial`은 일부만 따랐다(숫자 규칙과 부딪혔거나 맞는 장면이 부족), `unmet`은 맞는 장면을 찾지 못해 평소 방식으로 골랐다. `note`는 해요체 한두 문장이고 공백만이면 안 되며 NUL 금지. 지시 원문을 그대로 옮기지 않는다.
- 작업자는 payload `prompt`가 있을 때만 보내고, 없으면 키를 뺀다.
- 형식이 틀린 노트는 `post`처럼 백엔드가 노트만 버리고(경고 로그, 받은 원문과 모르는 키 이름은 남기지 않는다) 작업은 그대로 완료한다. `null`은 노트 없음이다.
- 백엔드는 받은 노트를 `editing_projects.prompt_note`(JSONB, 빈 값 허용)에 저장하고 공개 응답 `ProjectResponse.prompt_note`로 내보낸다. plan을 다시 돌리면 새 결과로 덮는다(노트가 없으면 비운다).
- 하위 호환·배포 순서: 옛 작업자가 키 없이 보내도 새 백엔드는 받는다. 결과 객체는 모르는 키를 거부하므로 새 작업자가 옛 백엔드에 `prompt_note`를 보내면 422이고 작업자는 그 작업을 다시 시도하지 않는 실패로 보고한다(1장). **백엔드를 먼저 배포한다.**

모든 종류의 `result`는 선택 키 `llm_cost_usd`(수, 0 이상 1000 이하, USD)를 더 받는다(2026-12-16 추가).
- 값: 그 작업 시도에서 작업자가 부른 `claude -p` 봉투의 `total_cost_usd` 합이다. 실패 응답이라도 봉투에 값이 있으면 더한다. 로컬 LLM(Ollama) 호출은 0이고, LLM을 부르지 않은 작업도 0을 보낸다. 작업자는 작업마다 0부터 센다(`worker/llm/claude_cli.py`의 `take_llm_cost`, `worker/runner/loop.py`).
- 백엔드는 성공한 작업의 `editing_jobs.llm_cost_usd`(`Numeric(10,4)`, 빈 값 허용)에 저장한다. 키가 없으면(옛 작업자) 빈 값이다. 문자열·불리언·음수·1000 초과는 422 `InvalidJobResult`다.
- 실패한 시도(`fail`, 리스 만료)의 비용은 보내지 않아 남지 않는다. 그래서 합계는 실제 청구보다 작을 수 있다.
- 하위 호환: 옛 작업자가 키 없이 보내도 새 백엔드는 받는다. 새 작업자가 옛 백엔드에 보내면 422로 거절되므로 백엔드를 먼저 배포한다(1장).

## 5. 산출물 이름

산출물은 프로젝트별 `artifacts/` 아래의 상대 이름으로 부른다. 이름 규칙: `^[A-Za-z0-9][A-Za-z0-9._-]*(/[A-Za-z0-9][A-Za-z0-9._-]*)*$`, 200자 이하, `..` 금지. 원본 영상은 이름으로 접근할 수 없고 `source_url`로만 읽는다.

| 용도 | 이름 규약 |
| --- | --- |
| 인물 대표 썸네일 | `persons/{person_id}.jpg` |
| 인물 트랙 썸네일 | `tracks/{track_id}.jpg` |
| 분석 결과(트랙, 샷 경계, STT 원본 등) | `analysis/*.json` |
| 숏폼 결과 영상 | `shorts/{short_id}.mp4` |
| 사진 홍보 영상의 입력 사진(사용자가 올린 것) | `inputs/{번호}.{확장자}` (번호는 1부터) |
| 여행일지 정리한 사진(EXIF 없음, 흐림 켜면 흐린 것, 촬영 시각순) | `clean/{n}.jpg` (n은 1부터) |
| 여행일지 사진 정보(좌표 없음) | `travel/meta.json` |
| 영상 여행일지·브이로그 장면(메타 없음, 흐림 켜면 흐린 것, 1080×1920 30fps, AAC 48kHz) | `clean/scenes/{k}.mp4` (k는 구성표 장면 번호, 1부터) |
| 영상 여행일지·브이로그 입력 정보(좌표 없음) | `diary/meta.json` |

여행일지 compose(2026-12-18 추가):
- `travel/meta.json`: `{"version": 1, "photos": [{"index": 올린 번호(1부터), "taken_at": "YYYY-MM-DDTHH:MM:SS" | null, "place": 도시 이름 | null}]}`. `show_place`가 거짓이면 `place`는 모두 null이다. 좌표는 넣지 않는다.
- 올리는 순서: `travel/meta.json` → `clean/*` → 원본 `inputs/*`를 EXIF 지운 사본(흐림 없음, 같은 이름·형식, 회전은 화소에 반영)으로 덮어쓰기. 중간에 실패해 다시 돌아도 위치·시각을 잃지 않게, 작업자는 `travel/meta.json`이 있으면 EXIF 대신 그것을 읽는다.
- 정렬: 촬영 시각 오름차순, 시각이 없는 사진은 올린 순서대로 뒤에 둔다.

영상 여행일지·브이로그 diary_compose(2026-12-18 추가):
- `diary/meta.json`: `{"version": 1, "items": [{"index": 올린 번호(1부터), "kind": "clip" | "photo", "taken_at": "YYYY-MM-DDTHH:MM:SS" | null, "place": 도시 이름 | null, "duration": 클립 길이(초, 클립만)}]}`. `show_place`가 거짓이면 `place`는 모두 null이다. 좌표는 넣지 않는다.
- 올리는 순서: `diary/meta.json` → `clean/scenes/*` → 원본 `inputs/*`를 메타 지운 사본으로 덮어쓰기(클립은 영상·소리 스트림 하나씩만 다시 인코딩 없이 옮기고 메타데이터·챕터·데이터 스트림을 버린다, 회전은 유지. 사진은 EXIF 지운 사본). 작업자는 `diary/meta.json`이 있으면 태그·EXIF 대신 그것을 읽는다.
- 정렬: 촬영 시각 오름차순, 시각이 없는 입력은 올린 순서대로 뒤에 둔다. 이 순서의 번호가 구성표 `item`이다.
- 흐림(`blur` 참): 클립 후보 구간 앞뒤 1.5초를 초당 5장으로 본 얼굴·번호판 트랙과 사진 얼굴을 함께 묶어 주인공(입력 2개 이상에 나온 묶음 중 나온 입력 수, 그다음 나온 초가 가장 큰 1명, 없으면 없음)을 뺀 얼굴과 번호판을 흐린다. clean 장면을 만들 때는 모든 프레임에서 얼굴을 다시 찾아 주인공 상자와 겹치지 않는 얼굴도 흐린다.

규약은 문서로만 정한다. 서버는 이름 형식과, complete 때 결과에 적힌 썸네일·출력 영상이 실제로 있는지만 확인한다.

## 6. EDL v0

원본은 `docs/spec/edl.schema.json`이다. AI 파트는 EDL을 만들기만 하고 렌더러는 읽기만 한다.

```json
{
  "version": 1,
  "cuts": [{"start": 12.0, "end": 18.5}, {"start": 20.0, "end": 31.0}],
  "subtitles": [{"start": 0.0, "end": 2.4, "text": "안녕하세요", "emphasis": false, "emphasis_words": ["안녕"]}],
  "stickers": [{"tag": "laugh", "start": 3.0, "end": 4.5, "x": 0.8, "y": 0.2, "scale": 1.0}],
  "filter": "warm",
  "blur_track_ids": ["face-3", "plate-1"],
  "reframe": [{"t": 0.0, "cx": 0.5, "cy": 0.45}],
  "hook_title": "이 장면이 시작이다",
  "end_card": "전체 영상이 궁금하다면"
}
```

| 키 | 형식 | 의미 |
| --- | --- | --- |
| `version` | `1` | 형식 버전 |
| `cuts` | 1개 이상 `{start, end}` | 원본 영상 기준 초. 시간순, 겹치지 않음, 모두 숏폼의 `[start, end]` 안. 이어 붙여 출력을 만든다 |
| `subtitles` | 2000개 이하 `{start, end, text(500자 이하), emphasis=false, emphasis_words=[], word_times=null}` | 출력 영상 기준 초. `emphasis`는 하이라이트 효과 자막, `emphasis_words`는 강조할 단어(10개 이하, 각 50자 이하). `word_times`는 낱말마다 `[start, end]`(250개 이하): 개수는 `text.split()` 낱말 수와 같고 start는 줄어들지 않으며 모두 자막 `start`~`end` 안이다. 숏폼 `style`이 `highlight`이면 render가 말하는 낱말을 칠하는 데 쓰고, `null`이면 풀자막처럼 그린다 |
| `stickers` | 200개 이하 `{tag(1~50자), start, end, x, y, scale=1}` | 출력 영상 기준 초. x·y는 0~1 화면 비율, scale은 0.05~3 |
| `filter` | 50자 이하 문자열 또는 `null`(기본) | LUT 프리셋 id |
| `blur_track_ids` | 1000개 이하, 각 100자 이하 | 블러할 얼굴·번호판 트랙 id |
| `reframe` | 5000개 이하 `{t, cx, cy}` | 출력 영상 기준 t초의 9:16 크롭 중심(0~1). `t` 오름차순이고, 같은 `t`인 키 두 개는 앞 값에서 뒤 값으로 순간 이동이다. 키 사이는 직선으로 잇는다. 비어 있으면 지금 배치(가로는 흐린 배경, 세로는 중앙 크롭) |
| `hook_title` | 40자 이하 문자열 또는 `null`(기본) | 첫 장면에 크게 보여 줄 훅 제목 |
| `end_card` | 100자 이하 문자열 또는 `null`(기본) | 마지막 안내 화면 문구 |

모든 구간은 `0 <= start < end`이다. 생략한 키는 기본값으로 채워져 render payload에 들어간다.

출력 길이는 `cuts`의 `end - start`를 모두 더한 값이다. `subtitles`·`stickers`의 `end`와 `reframe`의 `t`는 출력 길이 이하여야 한다(같은 값은 허용, 부동소수 오차 1e-6초까지 허용). 넘으면 plan complete가 422 `InvalidJobResult`다.
