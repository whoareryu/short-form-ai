# 설계: 인스타 자동 응답(instagram BC)

허브: [루트 CLAUDE.md](../../CLAUDE.md)

CutPick 인스타 계정에 온 릴스 댓글과 DM에 안내 문구로 자동 답한다. 코드는 `backend/apps/instagram/`, 문구와 키워드는 `backend/apps/instagram/replies.json` 한 파일에 둔다.

`replies.json`은 `keyword_replies`(키워드 묶음과 그 문구의 목록)와 `default_dm_reply`(키워드 없는 DM 문구)로 이뤄진다. 지금 항목은 순서대로 `기능`, `사용법`, `구조`(카드뉴스 세 세트의 주제 키워드, 원문은 각 세트 캡션 파일의 `[댓글 키워드와 DM 문안]`. 2026-12-21부터 게시 캡션·카드에는 DM 약속을 쓰지 않는다: 앱 검수 전이라 테스터에게만 답장이 간다), `컷픽`·`자료`(공통 안내)다.

## 1. 흐름
1. 메타가 `POST /api/instagram/webhook`으로 이벤트를 보낸다. 원본 바디의 `X-Hub-Signature-256`(sha256 HMAC, 키는 앱 시크릿)을 `hmac.compare_digest`로 확인하고 틀리거나 없으면 403.
2. 이벤트를 읽는다. 모르는 필드와 다른 종류의 이벤트(읽음, 반응, 멘션 등)는 넘긴다. 서명이 맞는데 모양이 틀린 항목(예: `text`가 null)은 경고 로그만 남기고 그 항목만 건너뛰며 200을 준다. 400·500을 주면 메타가 같은 본문을 계속 다시 보낸다.
   - 댓글: `entry[].changes[]`의 `field == "comments"`, `value.id`, `value.text`, `value.from.id`
   - DM: `entry[].messaging[]`의 `sender.id`, `message.mid`, `message.text`, `message.is_echo`
3. 판단(`ReceiveWebhookService`)
   - `is_echo`이거나 보낸 사람이 우리 계정(`IG_USER_ID`)이면 기록하지 않고 넘긴다.
   - 키워드는 공백을 모두 빼고 대소문자를 무시해 포함 여부로 본다. 한 글에 여러 항목의 키워드가 있으면 글 안의 위치와 상관없이 `replies.json` 순서상 먼저 나오는 항목의 문구를 쓴다(예: "기능 자료 주세요"는 `기능` 문구). 그래서 세트별 키워드를 공통 키워드(`컷픽`·`자료`)보다 앞에 둔다.
   - 댓글: 키워드가 있으면 그 키워드의 문구로 비공개 답장, 없으면 `skipped`. `구조`처럼 짧은 낱말이 일반 댓글에 섞여도 그 댓글 단 사람에게 비공개 답장 한 번이 갈 뿐이라 따로 거르지 않는다.
   - DM: 같은 보낸 사람에게 24시간 안에 보냈거나 보낼 차례인 답장이 있으면 `skipped`. 아니면 키워드가 있을 때 그 키워드의 문구, 없을 때 기본 문구. 실패한 답장은 24시간 계산에 넣지 않는다. 같은 사람의 DM 웹훅이 동시에 와도 한 번만 답하도록 판정 전에 보낸 사람 단위 트랜잭션 잠금(`pg_advisory_xact_lock`)을 건다.
   - 같은 댓글 id·메시지 mid는 기록 테이블의 유일 키로 한 번만 처리한다(메타가 다시 보내도 한 번).
4. 기록을 저장(요청 트랜잭션 commit)하고 바로 200을 준다. 보내기는 응답 뒤 백그라운드에서 DB 트랜잭션 밖에서 하고, 결과(`sent` 또는 `failed`)는 건마다 짧은 트랜잭션으로 기록한다. 실패나 예상 못 한 오류는 그 건만 `failed`로 남기고 로그를 쓴 뒤 다음 건을 계속한다. 재시도하지 않는다.

`GET /api/instagram/webhook`은 구독 확인이다. `hub.mode=subscribe`이고 `hub.verify_token`이 설정과 같으면 `hub.challenge`를 text/plain으로 돌려주고, 아니면 403.

## 2. 보내기(메타 그래프 API)
기존 게시(`devlog/publish.py`, `docs/design/devlog-shorts.md`)와 같은 Instagram API 통합 로그인 구성(비즈니스용 Facebook 로그인), `graph.facebook.com`, `v27.0`을 쓴다.

- 비공개 답장: `POST https://graph.facebook.com/v27.0/{IG_USER_ID}/messages`, `Authorization: Bearer <토큰>`, 본문 `{"recipient": {"comment_id": "<댓글 id>"}, "message": {"text": "..."}}`. 댓글이 달린 지 7일 안, 댓글 하나에 한 번만 보낼 수 있다.
- DM 답장: 같은 주소에 `{"recipient": {"id": "<IGSID>"}, "message": {"text": "..."}}`. 상대가 먼저 보낸 메시지에 대한 답이라 24시간 응답 창 안이다.
- 메시지 텍스트는 UTF-8 1000바이트 이하(한글은 한 글자 3바이트). `replies.json`을 읽을 때 문구마다 검사한다.
- 근거(2026-12-18 확인): 메타 문서 "Send a Private Reply to a Commenter"(`developers.facebook.com/docs/instagram-platform/private-replies/`)의 요구 사항 표에서 통합 로그인 열은 비즈니스 통합 시스템 사용자 토큰, `graph.facebook.com`, 권한 `instagram_basic`·`instagram_manage_comments`·`instagram_manage_messages`이고 예시 요청은 `/<APP_USERS_IG_ID>/messages`다. 페이지 토큰을 쓰는 Messenger 방식 문서(`developers.facebook.com/docs/messenger-platform/instagram/features/send-message`)는 `/PAGE-ID/messages`를 쓰지만 이 서비스는 페이지 자산 없이 인스타 계정만 연결한 구성이라 IG ID 주소를 쓴다.

## 3. 설정(`backend/.env`)
| 이름 | 뜻 |
| --- | --- |
| `IG_AUTOREPLY_ENABLED` | `true`일 때만 켜진다 |
| `IG_WEBHOOK_VERIFY_TOKEN` | 웹훅 등록 때 적는 확인 토큰 |
| `IG_APP_SECRET` | 서명 검증 키(메타 앱 시크릿) |
| `IG_USER_ID` | 인스타 계정 숫자 ID. 보내기 주소와 우리 계정 판별 |
| `IG_MESSAGING_TOKEN` | 메시지 보내기 토큰. 게시 토큰과 따로 둔다 |

켜기가 거짓이거나 값이 하나라도 비면 GET·POST 모두 404다. 토큰은 로그와 오류 메시지에 넣지 않는다.

## 4. 기록
테이블 `instagram_auto_replies`: `kind`(comment·dm), `source_id`(댓글 id·mid, 유일), `sender_id`, `result`(pending·sent·skipped·failed), `created_at`. `pending`은 저장했고 백그라운드가 보낼 차례인 상태다. 사람이 쓴 댓글·메시지 본문은 저장하지 않는다.

## 5. 메타 앱 준비 순서
1. 기존 앱의 비즈니스용 Facebook 로그인 구성(Instagram API 통합 로그인)에 권한 `instagram_basic`, `instagram_manage_comments`, `instagram_manage_messages`, `pages_manage_metadata`를 더하고 시스템 사용자 토큰을 새로 받아 `IG_MESSAGING_TOKEN`에 넣는다.
2. 인스타 앱 설정에서 "연결된 도구 → 메시지 접근 허용"을 켠다(꺼져 있으면 DM 웹훅이 오지 않는다).
3. 웹훅: 콜백 주소 `https://api.cutpick.co.kr/api/instagram/webhook`, 확인 토큰은 `IG_WEBHOOK_VERIFY_TOKEN`. 인스타 객체의 필드 `comments`, `messages`를 구독한다.
4. 계정 단위 구독을 등록한다: 메시지 토큰으로 `POST /{IG_USER_ID}/subscribed_apps?subscribed_fields=comments,messages` → `{"success":true}`, 같은 주소 GET에 두 필드가 보이는지 확인한다. 앱 웹훅 설정만으로는 이벤트가 오지 않는다(2026-12-21 운영에서 확인).
5. 앱은 게시(라이브) 상태여야 한다. 개발 모드에서는 앱 역할 계정의 실제 댓글·DM도 웹훅이 오지 않는다(메타 앱 화면 안내). 라이브라도 표준 액세스이면 앱 역할(관리자·개발자·테스터)이 있는 사람의 댓글·DM에만 웹훅이 오고 답할 수 있다. 테스터 계정으로 먼저 시험한다. 이때 우리 계정이 단 댓글의 웹훅에서 `from.id`가 `IG_USER_ID`와 같은지 확인한다(다르면 우리 댓글을 무시하지 못한다).
6. 일반 사용자에게 보내려면 위 권한의 고급 액세스(앱 검수)가 필요하고, 검수 전에 메타 비즈니스 인증(사업자등록증)이 있어야 한다. 2026-12-21 현재 `IG_AUTOREPLY_ENABLED=true`로 운영 중이며 테스터 계정에서 DM·댓글 키워드 답장을 확인했다. 사업자등록이 없어 검수는 보류했다.
