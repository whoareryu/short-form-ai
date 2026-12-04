# 설계: 로그인(identity BC)과 쿠키 세션

허브: [루트 CLAUDE.md](../../CLAUDE.md)

> 결정(사용자, 2026-12-04): 구글·카카오 로그인 2종, 쿠키 세션, 업로드는 로그인 필수, 같은 이메일이어도 제공자마다 다른 사용자, 기존 프로젝트는 쓰지 않는다. 화면은 `frontend/components/screens/LoginScreen.tsx`.

## 1. 구성

| 위치 | 맡는 일 |
| --- | --- |
| `backend/apps/identity` (새 BC) | 사용자(`identity_users`), OAuth 흐름, `/api/v1/auth/*` |
| `backend/core/matrix/grid_zion_session_manager.py` (새 core) | 세션 발급·조회·폐기, `auth_sessions` 테이블, `CurrentUserIdDep` |
| `backend/apps/editing` | 프로젝트에 `owner_id` 저장, 모든 `/projects` API를 로그인 사용자·소유자로 제한 |

- 세션을 core에 두는 이유: identity가 만들고 editing이 읽는다(두 BC가 쓰는 인프라). editing은 identity를 import하지 않고 `CurrentUserIdDep`로 사용자 ID만 받는다.
- `auth_sessions` ORM은 core에 있어 `alembic/env.py`가 이 모듈을 직접 import해 등록한다(BC ORM은 자동 등록).
- BC 간 ForeignKey는 두지 않는다. `auth_sessions.user_id`, `editing_projects.owner_id`는 ID만 저장한다.

## 2. 데이터

- `identity_users`: `id`(uuid), `provider`(`google`|`kakao`), `provider_subject`(구글 `sub`, 카카오 `id`), `email`(없을 수 있음), `name`(제공자 이름), `nickname`·`nickname_key`(서비스 이름과 casefold 값, 유일), `created_at`, `last_login_at`. 유일 키는 `(provider, provider_subject)`. **이메일로 계정을 합치지 않는다.**
- `auth_sessions`: `token_hash`(SHA-256, PK), `user_id`, `created_at`, `expires_at`. 쿠키에는 원본 토큰(32바이트 난수)만 있고 DB에는 해시만 둔다.
- `editing_projects.owner_id`(uuid, NOT NULL, 인덱스). 마이그레이션은 기존 프로젝트·작업 행을 지운다(운영 DB 0건 확인, 로컬 개발 데이터만 지워짐).

## 3. API (`/api/v1/auth`)

| 요청 | 동작 |
| --- | --- |
| `GET /{provider}/login?next=/...` | `state` 난수와 `next`를 쿠키(`cutpick_oauth_state`·`cutpick_oauth_next`, 10분, `Path=/api/v1/auth`)에 넣고 제공자 동의 화면으로 302 |
| `GET /{provider}/callback?code&state` | 쿠키의 `state` 확인 → code를 토큰으로 교환 → 사용자 조회·생성 → 세션 발급 → `cutpick_session` 쿠키 → 화면 `next`로 302. 실패하면 `/login?error=cancelled|expired|failed`로 302 |
| `GET /me` | `{id, provider, name, nickname, email}`. 세션이 없으면 401 `Unauthenticated` |
| `PUT /me/nickname` | `{nickname}`. 2~12자 한글·영문·숫자·`_`(422 `InvalidNickname`), 대소문자 무시 중복 금지(409 `NicknameTaken`) |
| `POST /logout` | 세션 폐기, 쿠키 삭제, 204 |

- 구글: `accounts.google.com/o/oauth2/v2/auth`(`openid email profile`) → `oauth2.googleapis.com/token`. `id_token`은 토큰 엔드포인트에서 TLS로 직접 받았으므로 서명 대신 `iss`·`aud`·`exp`만 확인한다(OIDC Core 3.1.3.7).
- 카카오: `kauth.kakao.com/oauth/authorize` → `kauth.kakao.com/oauth/token`(client secret 포함) → `kapi.kakao.com/v2/user/me`.
- 제공자 호출은 identity의 output port(`OAuthProvider`)로 두고 httpx 어댑터로 구현한다. 테스트는 가짜 provider로 돈다.
- `next`는 `/`로 시작하고 `//`·`\\`가 없는 출력 가능한 ASCII일 때만 받는다(오픈 리다이렉트 방지, 쿠키에 담을 수 있는 값).
- 같은 계정의 첫 로그인이 동시에 들어와 유일 키에 걸리면(`UserAlreadyExists`) 먼저 만든 사용자로 로그인한다. 제공자 응답 형식이 어긋나면 `OAuthFailed`로 `/login?error=failed`.

## 4. 쿠키와 CORS

- `cutpick_session`: `HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=30일`, Domain은 두지 않는다(운영·로컬 모두, 결정 2026-12-04). 쿠키는 API 호스트에만 묶이고, 화면은 쿠키를 읽지 않고 `credentials: "include"`로 API에 실어 보내기만 한다. 화면·API가 같은 사이트(`whoareryu.cloud`)라 SameSite=Lax로도 실린다. 다른 하위 도메인으로 세션이 새지 않는다. 로컬은 Secure 끔.
- CORS `allow_credentials=True`. 허용 출처는 지금처럼 목록·정규식으로만 연다(`*` 금지는 이미 검사).
- 화면 `lib/api.ts`는 `credentials: "include"`로 보낸다.
- CSRF: `SameSite=Lax`가 다른 사이트의 POST에 쿠키를 싣지 않는다. 같은 사이트(`*.whoareryu.cloud`)는 운영자 소유라 추가 Origin 검사는 두지 않는다.
- login·callback은 브라우저 이동 주소라 OpenAPI 문서에서 뺀다.

## 5. editing 변경

- `POST /projects`: 로그인 필수, `owner_id`=현재 사용자.
- 나머지 `/projects/{id}*`: 로그인 필수, 소유자가 아니면 **404**(남의 프로젝트 존재를 알리지 않는다).
- `/internal/jobs/*`(작업자)는 그대로 작업자 토큰만 쓴다.
- 세션이 없으면 401 `{error: "Unauthenticated"}`.

## 6. 화면 변경

- 닉네임(결정 2026-12-04): 로그인했는데 닉네임이 없으면 헤더의 `NicknameGate`가 닫을 수 없는 닉네임 창을 띄운다. 헤더에는 닉네임을 보이고, 누르면 바꿀 수 있다. 업로드는 닉네임을 정한 뒤에만 시작한다(화면에서만 막는다. API는 editing이 identity를 모르므로 막지 않는다).

- 업로드 화면: 처음에 `/auth/me`로 로그인 여부를 본다. 로그인하지 않은 채 파일을 고르거나 끌어 놓으면 안내 창 "로그인 후 영상을 올릴 수 있어요"를 띄우고, [로그인하기]를 누르면 `/login?next=/`로 간다.
- 헤더: 로그인하면 닉네임 버튼 하나(메뉴에 [닉네임 바꾸기]·[로그아웃]), 아니면 [로그인]. 처음 닉네임 창에는 [다른 계정으로 로그인]을 둔다.
- 어느 API든 401이 오면 `lib/api.ts`가 `/login?next=<현재 주소>`로 보낸다(`/auth/me`는 로그인 여부를 묻는 요청이라 제외). `/auth/me`가 연결 오류면 "로그인 안 함"으로 보지 않고 "서버에 연결할 수 없어요"를 띄운다.
- 결과 화면의 "링크 공유"는 없앴다. 프로젝트는 만든 계정에서만 열려 받은 사람은 404를 본다.

## 7. 설정(`backend/.env`)

`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `KAKAO_CLIENT_ID`(REST API 키), `KAKAO_CLIENT_SECRET`, `PUBLIC_API_BASE_URL`(콜백 주소 기준, 예 `https://cutpick-api.whoareryu.cloud`), `SESSION_COOKIE_DOMAIN`(운영·로컬 모두 빈 값), `SESSION_DAYS`(30).

## 8. 이번에 하지 않는 것

- 사용자별 사용량(토큰) 제한. 이번 변경으로 프로젝트마다 `owner_id`가 생기므로 다음 작업에서 이 값으로 센다.
- 프로젝트 목록 API(G-3). 소유자 필터가 생기면 바로 붙일 수 있다.
