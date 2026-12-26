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
| `GET /{provider}/login?next=/...` | `state` 난수, `next`, PKCE `code_verifier`(86자 난수)를 쿠키(`cutpick_oauth_state`·`cutpick_oauth_next`·`cutpick_oauth_verifier`, 10분, `HttpOnly`, `Path=/api/v1/auth`)에 넣고 제공자 동의 화면으로 302. verifier 쿠키는 제공자와 상관없이 만들지만 구글만 쓴다 |
| `GET /{provider}/callback?code&state` | 쿠키의 `state` 확인(verifier 쿠키가 없어도 `expired`) → code를 토큰으로 교환(구글은 `code_verifier`를 함께 보낸다) → 사용자 조회·생성 → 세션 발급 → `cutpick_session` 쿠키 → 화면 `next`로 302. 실패하면 `/login?error=cancelled|expired|failed`로 302 |
| `GET /me` | `{id, provider, name, nickname, email, is_admin}`(`is_admin`은 이메일이 `ADMIN_EMAILS`에 있는지, 목록 자체는 내보내지 않음). 세션이 없으면 401 `Unauthenticated` |
| `PUT /me/nickname` | `{nickname}`. 2~12자 한글·영문·숫자·`_`(422 `InvalidNickname`), 대소문자 무시 중복 금지(409 `NicknameTaken`) |
| `POST /logout` | 세션 폐기, 쿠키 삭제, 204 |

- 구글: `accounts.google.com/o/oauth2/v2/auth`(`openid email profile`, PKCE `code_challenge`=S256(verifier)) → `oauth2.googleapis.com/token`(`code_verifier` 포함, RFC 7636). 가로챈 code만으로는 토큰을 받지 못한다. `id_token`은 토큰 엔드포인트에서 TLS로 직접 받았으므로 서명 대신 `iss`·`aud`·`exp`만 확인한다(OIDC Core 3.1.3.7).
- 카카오: `kauth.kakao.com/oauth/authorize` → `kauth.kakao.com/oauth/token`(client secret 포함) → `kapi.kakao.com/v2/user/me`. PKCE는 적용하지 않는다(카카오 공식 REST API 문서에 PKCE 파라미터가 없다, 2026-12-21 확인).
- 제공자 호출은 identity의 output port(`OAuthProvider`)로 두고 httpx 어댑터로 구현한다. 테스트는 가짜 provider로 돈다.
- `next`는 `/`로 시작하고 `//`·`\\`가 없는 출력 가능한 ASCII일 때만 받는다(오픈 리다이렉트 방지, 쿠키에 담을 수 있는 값).
- 같은 계정의 첫 로그인이 동시에 들어와 유일 키에 걸리면(`UserAlreadyExists`) 먼저 만든 사용자로 로그인한다. 제공자 응답 형식이 어긋나면 `OAuthFailed`로 `/login?error=failed`.

## 4. 쿠키와 CORS

- `cutpick_session`: `HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=30일`, Domain은 두지 않는다(운영·로컬 모두, 결정 2026-12-04). 쿠키는 API 호스트에만 묶이고, 화면은 쿠키를 읽지 않고 `credentials: "include"`로 API에 실어 보내기만 한다. 화면·API가 같은 사이트(`cutpick.co.kr`)라 SameSite=Lax로도 실린다. 다른 하위 도메인으로 세션이 새지 않는다. 로컬은 Secure 끔.
- CORS `allow_credentials=True`. 허용 출처는 지금처럼 목록·정규식으로만 연다(`*` 금지는 이미 검사).
- 화면 `lib/api.ts`는 `credentials: "include"`로 보낸다.
- CSRF: `SameSite=Lax`가 다른 사이트의 POST에 쿠키를 싣지 않는다. 여기에 더해 `core/matrix/grid_sentinel_http_manager.py`의 `OriginCheckMiddleware`가 `cutpick_session` 쿠키가 실린 상태 변경 요청(POST·PUT·PATCH·DELETE)의 `Origin`(없으면 `Referer`의 출처)을 CORS와 같은 허용 출처로 검사해 아니면 403 `origin_forbidden`을 돌려준다. 세션 쿠키가 없는 요청(Bearer 앱, 로그인 전), `Origin`·`Referer`가 둘 다 없는 요청, 작업자(`/api/v1/internal/`)와 인스타 웹훅은 보지 않는다.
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

`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `KAKAO_CLIENT_ID`(REST API 키), `KAKAO_CLIENT_SECRET`, `PUBLIC_API_BASE_URL`(콜백 주소 기준, 예 `https://api.cutpick.co.kr`), `SESSION_COOKIE_DOMAIN`(운영·로컬 모두 빈 값), `SESSION_DAYS`(30).

## 8. 이번에 하지 않는 것

- 사용자별 사용량(토큰) 제한. 이번 변경으로 프로젝트마다 `owner_id`가 생기므로 다음 작업에서 이 값으로 센다.
- 프로젝트 목록 API(G-3). 소유자 필터가 생기면 바로 붙일 수 있다. (2026-12-11에 추가: `docs/design/backend-editing.md`의 `GET /api/v1/projects`)

## 9. 앱 로그인: 토큰 로그인과 Bearer

상태: Claude 결정(사용자가 병렬 진행 지시, 2026-12-11). 계획은 `docs/plans/flutter-app.md` 2장 0단계 1·2번.

앱(Flutter)은 구글·카카오 네이티브 SDK로 로그인하고, SDK가 받은 토큰을 서버에 넘겨 세션 토큰을 받는다. 세션은 웹과 같은 `auth_sessions`다. 웹 흐름(쿠키·리다이렉트)은 바뀌지 않는다.

### Bearer
- `session_token(request)`(core)는 `cutpick_session` 쿠키를 먼저 보고, 없을 때만 `Authorization: Bearer <세션 토큰>`을 본다. `CurrentUserIdDep`과 `POST /logout`이 이 함수 하나를 쓰므로 둘 다 Bearer로도 된다.
- 쿠키와 헤더가 함께 오면 쿠키가 이긴다(웹 동작 그대로).
- 위조·만료·폐기된 토큰은 쿠키와 같이 401 `Unauthenticated`.
- CSRF: 다른 사이트의 페이지는 `Authorization` 헤더를 붙인 요청을 CORS 허용 없이 보낼 수 없다. 헤더 토큰은 브라우저가 자동으로 싣지 않으므로 새 위험이 없다.

### `POST /api/v1/auth/{provider}/token`
- 요청 `{"token": "<SDK가 받은 토큰>"}`(1~4096자). 구글은 ID 토큰, 카카오는 액세스 토큰.
- 응답 200 `{session_token, expires_at, user: {id, provider, name, nickname, email, is_admin}}`. 쿠키는 굽지 않는다. `Cache-Control: no-store`.
- 사용자 조회·생성·세션 발급은 콜백과 같은 코드(`_login`)를 쓴다. 같은 제공자 계정이면 웹과 앱이 같은 사용자다.
- 오류: 토큰이 우리 앱 것이 아니거나 무효·만료 401 `InvalidProviderToken`, 제공자와 통신 실패 502 `OAuthFailed`, 그 제공자의 앱 설정이 비었으면 503 `ProviderNotConfigured`, 본문 검증 실패 422.
- 검증은 identity의 output port `AppTokenVerifier.verify(token) -> ProviderProfile`로 두고 제공자마다 httpx 어댑터로 구현한다. 테스트는 가짜 verifier로 돈다.

구글(`google_app_token.py`):
- `GET https://oauth2.googleapis.com/tokeninfo?id_token=<토큰>`. 구글이 서명·만료를 검증해 준다(JWT 라이브러리를 들이지 않는다). 200이 아니면 401.
- 받은 값을 다시 본다: `aud`가 `GOOGLE_APP_CLIENT_IDS` 목록 안, `iss`가 `accounts.google.com` 또는 `https://accounts.google.com`, `exp`가 지금보다 뒤, `sub`가 있음. 하나라도 어긋나면 401.
- 이메일은 `email_verified`가 참(`"true"` 또는 `true`)일 때만 쓴다.

카카오(`kakao_app_token.py`):
- `GET https://kapi.kakao.com/v1/user/access_token_info`(Bearer). 401·400이면 무효 토큰 401. 응답의 `app_id`가 `KAKAO_APP_ID`와 다르면 401(다른 앱이 받은 토큰을 거부한다).
- 그다음 `GET https://kapi.kakao.com/v2/user/me`로 사용자를 얻는다. 해석은 웹 콜백과 같은 함수. `id`가 토큰 정보의 `id`와 다르면 401.

### 설정
- `GOOGLE_APP_CLIENT_IDS`: 쉼표로 나눈 구글 OAuth 클라이언트 ID 목록(앱 SDK가 받은 ID 토큰의 `aud`). 웹 `GOOGLE_CLIENT_ID`를 자동으로 넣지 않는다. 앱이 서버 클라이언트 ID로 ID 토큰을 받으면 그 값을 이 목록에 적는다.
- `KAKAO_APP_ID`: 카카오 콘솔의 숫자 앱 ID.
- 비어 있으면 그 제공자의 토큰 로그인은 503 `ProviderNotConfigured`. 웹 로그인 설정(`*_CLIENT_ID`·`*_CLIENT_SECRET`)과 서로 영향이 없다.

## 10. 개발 중 접근 제한(허용 이메일 목록)

> 상태: 승인됨(2026-12-15, 로그인부터 막기). 개발 단계라 초대한 계정만 쓰게 한다.

- 설정: `ALLOWED_EMAILS`(`Settings.allowed_emails`). 쉼표로 여러 개, 대소문자·앞뒤 공백 무시(`Settings.allowed_email_set`). 비우면 제한 없음(로컬 개발·테스트 기본. `backend/tests/conftest.py`가 빈 값으로 시작한다). 실제 이메일은 운영 `backend/.env`에만 쓴다.
- 비교하는 이메일은 제공자가 확인한 이메일뿐이다(구글 `email_verified`, 카카오 `is_email_valid`·`is_email_verified`). 이메일이 없는 계정은 목록이 있으면 거절한다.

막는 곳:
1. 로그인: 유스케이스 `_login`(웹 콜백 `GET /{provider}/callback`과 앱 `POST /{provider}/token`이 같이 쓴다)이 사용자를 찾거나 만들기 전에 검사해 `AccessRestricted`를 낸다. 사용자 행·세션을 만들지 않는다. 웹 콜백은 `{화면}/login?error=access_restricted&next=...`로, 앱 토큰 로그인은 403 `{"error": "access_restricted"}`.
2. 로그인한 사용자: core `current_user_id`(`CurrentUserIdDep`)가 세션 사용자의 이메일을 `identity_users`에서 읽어(identity를 import하지 않고 테이블 이름으로) 목록에 없으면 403 `access_restricted`. `/auth/me`, 닉네임, 모든 `/projects` API가 여기에 걸린다. 로그아웃, `/api/v1/internal/`(작업자 토큰), `/health`는 이 의존성을 쓰지 않아 영향이 없다.

- 오류 이름은 다른 오류와 달리 클래스 이름이 아니라 `access_restricted`다. 웹 리다이렉트 코드와 맞춰 화면이 한 이름으로 처리한다.
- 화면: 로그인 화면이 `?error=access_restricted`에 "지금은 개발 중이라 초대된 사용자만 이용할 수 있어요."를 보인다. `lib/api.ts`는 어느 요청이든 403 `access_restricted`를 받으면 그 안내로 보내고, `getMe`는 null(로그인 안 함)로 다룬다. 다른 계정으로 다시 로그인할 수 있다.
- 운영 반영: 운영 `backend/.env`에 값을 넣은 뒤 `docker compose -f docker-compose.prod.yml up -d`로 다시 띄운다(자동 배포는 새 커밋이 있을 때만 다시 띄운다). 제한을 풀 때는 값을 비우고 같은 명령.
