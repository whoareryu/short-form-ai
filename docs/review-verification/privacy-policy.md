# 검증 기록: 개인정보처리방침 초안(/privacy)의 근거

허브: [루트 CLAUDE.md](../../CLAUDE.md)

2026-12-16, 개발 폴더. 법률 검토 전 초안이다.
- 운영자 이름 "컷픽"과 문의 메일은 사용자가 정했다. 문의 메일은 임시다.
- 예전 초안 PR #27(12-15 닫힘)을 바탕으로, 지금 코드에서 다시 확인한 사실만 화면에 적었다.
- 처음 시행일은 머지한 날(2026-12-16)로 넣었다. 지금 화면의 시행일은 2026-12-21이고, 그 전 판은 화면 10절 변경 이력에 적었다(8절). 화면에 남은 `[확인 필요]` 표시는 없다.

## 1. 코드에서 확인한 사실(화면 문장의 근거)
| 화면 문장 | 근거 |
|---|---|
| 로그인으로 받는 값: 제공자 식별값, 이름, 확인된 이메일 | `backend/apps/identity/adapter/outbound/orms/user_orm.py`. 구글은 `email_verified`일 때만(`oauth/google_oauth.py`), 카카오는 `is_email_valid`·`is_email_verified`일 때만(`oauth/kakao_oauth.py`) |
| 초대 목록 밖 계정은 저장하지 않는다 | `backend/apps/identity/app/use_cases/auth_use_cases.py`(`ALLOWED_EMAILS` 검사가 사용자 행보다 먼저) |
| 쿠키 `cutpick_session` 30일, 서버에는 해시만 | `backend/core/matrix/grid_zion_session_manager.py`, `grid_keymaker_secret_manager.py` |
| 만료된 세션 기록은 매일 DB 백업 뒤 자동으로 지운다 | 로그아웃은 바로 지운다(`revoke_session`). 만료 행은 `backend/scripts/prune_expired_records.py`가 `expires_at <= now`로 지운다(7절) |
| 브라우저 저장소 값(로고 인트로를 봤는지)은 서버로 보내지 않는다 | `components/landing/LogoIntro.tsx`(2026-12-27 소개 영상 `IntroPlayer`를 대신함, 2026-12-16 테마 선택 저장을 없앴다) |
| 얼굴 특징값은 저장하지 않는다. 썸네일과 위치는 저장한다 | `worker/faces/persons.py`(`faces.json`에 벡터 없음), `runner/handlers/preprocess.py`(`persons/pN.jpg`, 임시 폴더) |
| 영상·사진 14일, DB 백업 30일·로컬 14개 | `backend/scripts/setup_r2_bucket.py`, `backend/scripts/backup_db.sh` |
| (당시) DB 기록은 지우는 코드가 없다. 탈퇴·90일·1년 파기가 생긴 뒤의 문장은 9절 | 라우터에 DELETE 경로 없음. `docs/plans/ops-readiness-2026-12.md` P1 |
| Anthropic에 보내는 것: 기본 경로에서 `split`(자막 문장·시각), `scenes`(대표 화면) | `worker/llm/tasks.py`(기본 경로), `worker/.env.example` |
| 사진·요청문(`compose`)은 기본 로컬 | 같은 파일. 운영 `worker/.env`의 `CUTPICK_LLM_ROUTE`는 읽지 않았다 |
| 분석·광고 스크립트 없음, 외부 요청은 jsDelivr 글꼴 | `frontend/package.json`, `frontend/app/layout.tsx` |
| 관리자: 지정 이메일만, 이메일 가림, 원문 보기 기록 | `grid_zion_session_manager.py`(`ADMIN_EMAILS`), `backend/apps/admin/domain/value_objects/masked_email.py`, `admin_router.py`(`reveal_email` 감사). 사유는 선택 입력이라 "사유를 적어야"라고 쓰지 않았다 |
| 관리자 열람 기록 2년 보관, 지나면 매일 DB 백업 뒤 자동으로 지운다 | `docs/design/admin-dashboard.md`. `admin_audit_logs`에 관리자 id, 행동, 대상, 경로, 결과, 시각, 사유를 남긴다. 처음에는 지우는 코드가 없어 "최소 2년"으로 썼고, `prune_expired_records.py`가 730일 넘은 행을 지우게 된 뒤 "2년"으로 고쳤다(7절) |
| 사진 홍보 영상의 사진(줄인 사본)·요청문, 말 영상 판정·분위기·스티커 단계의 자막도 설정에 따라 Anthropic으로 갈 수 있다 | `worker/llm/tasks.py`(`ROUTE_DEFAULTS`, `route`, `judge_speech`), `worker/llm/compose.py`(`compose_storyboard`가 사진 이미지와 요청문을 보냄). 운영 값을 읽지 않았으므로 넓게 고지 |
| 서버 오류 기록: 장애가 났을 때의 오류 내용. 요청마다 남는 서버 접속 기록은 남기지 않는다 | 운영 시작 명령(`backend/scripts/start.sh`, `backend/Dockerfile`)이 `--no-access-log`로 uvicorn 접근 로그를 끈다. 오류 로그(`uvicorn.error`, 앱 `logger`)는 남는다. 작업자 로그에는 작업 id·종류·오류 내용만(7절) |
| 서버 오류 기록은 재배포로 새로 띄울 때까지 남는다 | 도커 로그 상한(`max-size`·`max-file`) 설정이 없다. 재시작으로는 안 지워지고, 배포가 뜸하면 기간 제한이 없다(`docs/plans/ops-readiness-2026-12.md` P2) |
| 장애 알림으로 실패한 서비스 기록 끝 20줄이 갈 수 있다 | `scripts/notify.sh`(ntfy·디스코드·슬랙, 주소가 없거나 실패하면 `alerts.log`), `scripts/deploy/cutpick-notify@.service`(`journalctl -n 20`). 이 알림을 거는 서비스: 작업자, 자동 배포, DB 백업, devlog |
| jsDelivr로 글꼴을 받는다 | `frontend/app/layout.tsx`(Pretendard CSS) |
| Vercel 함수 지역 기본값 iad1 | `frontend/vercel.json` 없음, 저장소에 regions 설정 없음 |

## 2. 같이 고친 화면 문구
- 로그인 화면의 "이름과 이메일만 받고, 영상은 14일 뒤 자동으로 지워져요"는 사실과 달랐다. 그래서 "계정의 이름과 이메일을 받고, 올린 영상·사진은 14일 뒤 자동으로 지워져요"로 고치고 처리방침 링크를 붙였다.
- 첫 화면 바닥글과 이용 약관에 처리방침 링크와 문의처를 넣었다.

## 3. 국외 이전과 처리 위탁(화면 4절)의 근거
- 계약 이행에 필요한 처리위탁·보관이라 처리방침에 공개하면 별도 동의 없이 옮길 수 있다(개인정보 보호법 제28조의8 제1항 제3호 가목). 제2항 각 호(항목, 국가·시기·방법, 받는 자 이름·연락처, 목적·보유기간, 거부 방법·절차·효과)를 업체마다 표에 적었다. 처리위탁 공개(제26조)도 같은 표로 한다.
- 거부: 문의 메일로 알리면 되지만, 이 업체 없이는 서비스를 줄 수 없어 이용이 어렵다고 적었다.
- Anthropic: 상용 API 입력·출력은 학습에 쓰지 않고 30일 안에 자동 삭제(이용정책 위반 조사 때 최대 2년). 저장은 미국, 처리는 미국·유럽·아시아·호주 일부. 출처: privacy.claude.com 7996866, 7996868, 7996890, anthropic.com/legal/commercial-terms.
- Vercel: 정적 파일은 가까운 CDN 지점, 함수 기본 지역 iad1(미국). 런타임 로그 보관은 요금제별(Hobby 1시간, Pro 1일 등)인데 저장소에서 요금제를 알 수 없어 "Vercel 정책에 따름"으로 썼다. 출처: vercel.com/legal/privacy-policy, vercel.com/docs/logs/runtime.
- Cloudflare: 주로 미국·EEA에 저장. Tunnel 처리 기록의 보관 기간은 확인하지 못해 "Cloudflare 정책에 따름"으로 썼다. 출처: developers.cloudflare.com/r2/reference/data-location, cloudflare.com/privacypolicy.
- jsDelivr(Volentio JSD Limited, 영국, legal@jsdelivr.com): IP, 브라우저, 리퍼러(도메인), 요청 주소.
- 관리자 열람 기록: 안전성 확보조치 기준 제8조는 접속기록 1년 이상(5만 명 이상이거나 민감정보면 2년)이다. 설계는 2년이다. 처음에는 지우는 코드가 없어 "최소 2년"으로 썼고, 자동 삭제가 생긴 뒤 "2년"으로 고쳤다(7절).
- 안전성 확보 조치는 코드·설정에서 확인한 것만 적었다. 정보주체 1만 명 미만 소상공인·개인은 내부 관리계획을 생략할 수 있다(고시 제4조 제1항 단서). 화면에는 쓰지 않았다.
- 법령 문구는 비공식 미러(casenote.kr, itwiki.kr)로 확인했고 law.go.kr 대조는 못 했다.

## 4. 사람이 정하거나 확인할 것
1. R2 버킷 위치: 사용자가 대시보드에서 Asia-Pacific (APAC)으로 확인했다(2026-12-16). Cloudflare는 APAC 안의 국가를 공개하지 않아, 제28조의8 제2항 2호의 "국가" 기재로 충분한지는 법률 확인이 필요하다.
2. 시행일: 처음 2026-12-16(사용자 승인으로 머지하는 날 넣음). 이후 판은 12-17, 12-18, 2026-12-21(8절)
3. `backend/scripts/setup_r2_bucket.py`의 14일 삭제 규칙이 운영 버킷에 실제로 적용됐는지(저장소로는 확인할 수 없다)
4. 운영 `CUTPICK_LLM_ROUTE` 값. 화면은 다른 단계도 갈 수 있다고 넓게 고지했다
5. Vercel 요금제(런타임 로그 보관 기간이 달라진다)
6. 개인정보 보호책임자 실명 기재 여부(제30조 제1항 6호는 성명 또는 부서명과 연락처. 지금은 "컷픽"과 문의 메일)
7. 도커 로그 상한(`max-size`·`max-file`) 설정 필요(`docs/plans/ops-readiness-2026-12.md` P2, sudo)
8. 자동 삭제 기능: 만료된 로그인 세션 기록, 관리자 열람 기록(2년 뒤)은 해결(이 PR): `backend/scripts/prune_expired_records.py`가 매일 백업 뒤 방문 로그(90일)와 함께 지운다(세션은 `expires_at`이 지난 행, 열람 기록은 `at`이 730일 넘은 행). 회원 정보·프로젝트 기록(탈퇴 기능)은 9절에서 해결했다. 화면 문장은 7·9절에서 고쳤다
9. 관리자 기록의 `ip_hash`: 관리자 PR 3(방문 기록)에서 채운다(아래 6절). 같은 PR에서 구현했다(`admin_audit_middleware.py`)
10. 법령 문구 law.go.kr 대조
11. 위탁 계약(각사 약관·DPA) 체결 여부 확인
12. 서버 접속 기록(uvicorn 접근 로그)에 OAuth 콜백의 일회용 `code`·`state`가 쿼리째 남던 문제: 해결(이 PR). 운영 시작 명령(`backend/scripts/start.sh`, `backend/Dockerfile`)에 `--no-access-log`를 붙여 uvicorn 접근 로그를 껐다. 요청 기록은 `access_logs`(쿼리 제외)가 맡고, 오류 로그(`uvicorn.error`, 앱 `logger`)는 그대로 남는다. 화면 문장은 7절에서 고쳤다

정한 것(2026-12-16, 사용자):
- (12-21에 바뀜, 9절) 회원 정보·프로젝트 기록은 삭제를 요청할 때까지 보관하고, 요청하면 지체 없이 지운다. 탈퇴 기능은 나중에 만든다
- (12-21에 바뀜, 9절) 만 14세 미만 가입 제한 문구는 넣지 않는다. 참고: 만 14세 미만의 개인정보를 처리하려면 법정대리인 동의가 필요하다(개인정보 보호법 제22조의2). 초대한 사람만 쓰는 지금과 달리, 일반에 열 때는 다시 본다

## 5. 확인
- 처음 초안: `npm run typecheck` 통과. 로컬 `next dev`에서 `/privacy`를 390·1440 크기로 찍어 봤다. `scripts/check.sh` 통과.
- 자리표시를 채운 뒤(2026-12-16): `npm run typecheck`, `harness/checks/check_star.py` 통과. 화면은 눈으로 다시 찍어 보지 않았다.

## 6. 방문 기록(관리자 PR 3) 추가
2026-12-16. 설계 `docs/design/admin-dashboard.md` 4장(4.1~4.6)과 같은 PR의 백엔드 구현(요청 기록 미들웨어, `access_logs` 테이블, 비콘 라우트 `POST /api/v1/beacon`)을 근거로 고쳤다. 아래 열 이름은 머지 전 검토에서 구현(`backend/core/matrix/grid_operator_access_log_manager.py`, 마이그레이션 `593a14c6e0a3`)과 맞는지 확인했다.

| 화면 문장 | 근거 |
|---|---|
| 서비스 이용 기록: 시각, 경로(쿼리 제외), 응답 결과, 처리 시간, User-Agent 200자, 국가, 회원 번호 | 설계 4.1 `access_logs` 열(`at`, `path`, `status`, `duration_ms`, `ua`, `country`=`CF-IPCountry`, `user_id`는 세션이 확인된 경우만) |
| IP 앞부분(IPv4 /24, IPv6 /48)과 열쇠를 쓴 해시, 원래 IP는 저장 안 함 | 설계 4.3(`ip_prefix`, `ip_hash`=HMAC-SHA256(`ACCESS_LOG_IP_KEY`에서 유도한 IP 전용 하위 키), 2026-12-21부터 이메일 해시와 하위 키를 나눔) |
| 로그인 거절 시 이메일의 가린 값과 바꾼 값 | 설계 4.1 `event=login_denied`, `email_hash`(HMAC)와 가린 이메일을 `detail`에. 그래서 "초대 목록 밖 계정은 정보를 저장하지 않는다"를 "회원 정보를 저장하지 않는다 + 이용 기록에 남긴다"로 고쳤다 |
| 화면 방문 기록: 페이지 경로와 들어온 사이트 도메인, 쿠키·외부 분석 도구 없음 | 설계 4.2 자체 비콘 `{path, referrer_host}`. 화면 `frontend/components/VisitBeacon.tsx`는 쿠키·브라우저 저장소를 만들지 않고 로그인 쿠키도 보내지 않는다(`credentials: "omit"`). 들어온 사이트는 첫 방문에만, 같은 사이트면 비운다 |
| 목적: 부정 이용 방지, 보안 사고 확인, 서비스 개선(방문 통계) | 설계 4.6, 감지 규칙(5장) |
| 90일 뒤 자동 삭제(매일 백업 뒤 정리) | 설계 4.4(백업 단위가 백업 뒤 정리 명령을 부른다). 지운 기록도 DB 백업에 최대 30일 남는 것은 5절 기존 문장이 덮는다 |
| 관리자 열람 기록에도 IP를 바꾼 값으로 남긴다 | `admin_audit_logs.ip_hash`(4절 9번) |
| (당시) 기존 "서버 접속 기록"(uvicorn) 문장 유지, "브라우저 정보는 남기지 않아요"는 "이 기록에는 브라우저 정보가 없어요"로 범위를 좁혔다 | 그때 uvicorn 기본 접근 로그에는 User-Agent가 없었다. 이후 접근 로그를 꺼서 이 문장은 "서버 오류 기록"으로 바뀌었다(7절) |

시행일 문장은 바꾸지 않았다(사용자가 따로 정한다).

## 7. 자동 삭제와 서버 접근 로그 끄기 반영
2026-12-16. 같은 PR의 백엔드 변경(`backend/scripts/prune_expired_records.py`, `backend/scripts/start.sh`, `backend/Dockerfile`)을 근거로 화면 문장을 고쳤다. 시행일 문장은 바꾸지 않았다.

| 화면 문장 | 근거 |
|---|---|
| 3절 로그인 세션: 기간이 끝난 세션 기록은 매일 DB 백업을 마친 뒤 자동으로 지운다 | `prune_expired_sessions`가 `expires_at <= now`인 행을 지운다. 매일 백업(`backup_db.sh`) 뒤에 부른다 |
| 3절 관리자 열람 기록: 2년(법정 최소 1년), 지나면 매일 백업 뒤 자동 삭제. 7절도 "최소 2년"을 "2년"으로 | `prune_admin_audit_logs`가 730일 넘은 행을 지운다 |
| 5절: "자동 삭제 기능은 준비 중" 두 문장을 지우고, 목록에 만료 세션·2년 지난 열람 기록 자동 삭제 추가 | 위 두 단계 |
| 2·3절 "서버 접속 기록"을 "서버 오류 기록"으로 좁혔다(오류 내용, 재배포까지 보관). 요청마다 남는 접속 기록은 남기지 않는다고 적었다 | `--no-access-log`. 오류 로그는 남고, 요청 기록은 `access_logs`(쿼리 제외)가 맡는다 |

## 8. 2026-12-21 판: 개인정보 보호법 점검에서 빠진 기재 보완
코드에서 확인한 사실만 적었다. 보호책임자 성명·메일, DB 기록 보유기간, 탈퇴 기능, 만 14세 미만 문구, R2 국가는 사용자 결정을 기다려 바꾸지 않았다.

| 화면 문장 | 근거 |
|---|---|
| 2절 인스타그램 자동 답장: @cutpick.ai에 키워드 댓글·DM을 보내면 자동 답장, 저장은 IGSID·댓글·메시지 id·시각·처리 결과, 본문은 저장 안 함, DM은 같은 사람에게 24시간에 한 번 | `backend/apps/instagram/adapter/outbound/orms/auto_reply_orm.py`(`kind`, `source_id`, `sender_id`, `result`, `created_at`), `backend/apps/instagram/app/use_cases/autoreply_use_cases.py`(`DM_EVERY`, 본문은 `reply_for`로 키워드만 본다), 계정 이름은 `devlog/frames.py`(`ACCOUNT`) |
| 3·5절 인스타그램 자동 답장 기록 30일 뒤 자동 삭제 | 같은 날 백엔드 변경에서 `backend/scripts/prune_expired_records.py`에 30일 정리 단계를 넣는다(이 화면 변경과 함께 머지해야 사실이 된다) |
| 4절 Meta: 보내는 것은 댓글 id 또는 IGSID와 답장 문구 | `backend/apps/instagram/adapter/outbound/graph/graph_message_sender.py`(`recipient`, `message.text`) |
| 4절 Slack: 규칙 이름·등급, IP 대역, 국가, 횟수, 처음·마지막 시각, 경로 예시, 관리자 화면 주소. 원래 IP·IP 해시·이메일 없음, 6시간에 한 번 | `backend/apps/admin/app/use_cases/alert_use_cases.py`(`alert_text`, `REPEAT`), `backend/apps/admin/adapter/outbound/notify/slack_webhook_sender.py`. 경로는 `access_logs.path`(쿼리 제외) |
| 4절 Anthropic: 기본으로 claude에 가는 단계는 `split`·`scenes`·`caption`·`diary` | `worker/llm/tasks.py`(`ROUTE_DEFAULTS`). 글 쓰기 입력은 `worker/llm/caption.py`(`ShortPosts.write`, `write_promo_post`, `write_travel_post`, `write_diary_post`: 이미지·소리 없음), 브이로그 장면 고르기 입력은 `worker/llm/diary.py` 첫 설명 |
| 4절 알림 서비스 이름: ntfy, Discord, Slack 중 설정한 한 곳 | `scripts/notify.sh`(`CUTPICK_ALERT_URL`, `CUTPICK_ALERT_FORMAT`: plain·discord·slack) |
| 4절 제3자 제공 없음, 가명정보 처리 없음 | 위탁 표 밖으로 개인정보를 넘기는 코드가 없다. 가명처리 기능이 없다 |
| 2절 쿠키 거부 방법과 효과 | 로그인은 `cutpick_session`·`cutpick_oauth_*` 쿠키로만 유지한다(1절 근거) |
| 6절 본인 확인(가입한 계정 이메일), 대리인(위임장), 처리 정지 거절 사유와 이의제기 | 개인정보 보호법 제35조~제38조. 화면에 요청 기능이 없어 메일로 받는다 |
| 9절 대검찰청(1301, spo.go.kr), 경찰청(182, ecrm.police.go.kr) | 처리방침 작성지침의 권익침해 구제 기관 |
| 10절 시행일 2026-12-21, 변경은 시행 7일 전 이 페이지에 알림, 변경 이력 | 이전 판 시행일은 `git log -- frontend/components/screens/PrivacyScreen.tsx`(12-16 처음, 12-17, 12-18) |

## 9. 화면 탈퇴, 보관 기간, 만 14세, 로그인 보안 쿠키 반영
2026-12-21. 탈퇴 기능(브랜치 `feat/account-withdraw`, PR #211)과 PKCE(PR #189 `fix/backend-pkce-origin`)를 근거로 화면 2·3·5·6·8·10절을 고쳤다. 8절에서 사용자 결정을 기다리던 탈퇴, 보유기간, 만 14세, 보호책임자 표기(성명 대신 "컷픽 개인정보 보호 담당", 메일은 그대로)를 이 절에서 반영했다. 10절 "시행 7일 전에 알려요"에 맞춰 이 변경은 2026-12-21에 공지하고 2026-12-28에 시행한다(결정 2026-12-21). 첫 시행일 문장과 8절 판의 12-21 이력 줄은 그대로 두고, 10절 변경 이력에 "2026년 12월 28일 시행(12월 21일 공지)" 줄을 더했다.

| 화면 문장 | 근거 |
|---|---|
| 계정 메뉴 [탈퇴하기]에서 확인 문구 '탈퇴'를 입력하면 바로 탈퇴, 되돌릴 수 없음 | `frontend/components/AuthMenu.tsx`, `frontend/components/WithdrawDialog.tsx`, `frontend/lib/auth.ts`(`WITHDRAW_PHRASE`), `DELETE /api/v1/auth/me`(`auth_router.py`) |
| 탈퇴하면 계정 정보, 세션, 프로젝트(받아쓰기·요청문·인물 정보·평가·다운로드 기록), 원본·결과 영상을 바로 지운다 | `backend/apps/identity/app/use_cases/account_use_cases.py`(`_delete`), `backend/core/matrix/grid_smith_erasure_manager.py`(`CoreRecordsEraser`가 `auth_sessions` 삭제), `backend/apps/editing/adapter/outbound/repositories/sqlalchemy_project_data_store.py`(평가·다운로드·작업·프로젝트 행), `r2_prefix_storage.py`(R2 `projects/{id}/`) |
| 처리 중 작업이 있으면 끝난 뒤 탈퇴할 수 있다 | `AccountBusy`(409), 작업 상태 `queued`·`running` |
| 방문 기록은 기간까지 남기고 회원 번호만 끊는다 | `CoreRecordsEraser.erase`가 `access_logs.user_id`를 NULL로 바꾼다 |
| 관리자 열람 기록은 기간까지 남기고 회원 계정 연결을 끊는다. 탈퇴·파기 기록(시각, 지운 개수, 지운 회원 번호)도 남긴다 | `sqlalchemy_audit_log.py`(`unlink_actor`가 `actor_user_id`를 NULL로), `backend/apps/admin/app/use_cases/deletion_use_cases.py`(`user_delete`, `target=user:<id>`, 지운 수 요약). 이메일 원문 보기 기록의 `target=user:<id>`는 그대로 남지만 사용자 행이 지워져 어느 계정과도 이어지지 않는다. 그래서 "연결을 끊는다"로 쓰고 탈퇴 기록이 회원 번호를 담는다고 따로 적었다 |
| 프로젝트 기록은 만든 날부터 90일 뒤 지운다(처리 중은 건너뜀) | `backend/scripts/prune_expired_records.py`(`PROJECT_DAYS = 90`, `created_at` 기준, 매일 백업 뒤) |
| 원본·결과 영상 파일은 그보다 이른 14일 뒤 지워진다 | `backend/scripts/setup_r2_bucket.py`(`--retention-days` 기본값 14, `projects/` 수명주기 규칙). 운영 버킷 적용 여부는 4절 3번 그대로 |
| 1년 동안 로그인하지 않은 계정은 탈퇴와 같은 방식으로 지운다. 미리 알리는 메일은 없다 | `prune_expired_records.py`(`INACTIVE_ACCOUNT_DAYS = 365`, `last_login_at` 기준, `DeleteAccount`와 같은 `_delete`). 메일 보내기 기능이 없어 사전 통지를 약속하지 않았다 |
| 평가·이유·다운로드 기록, AI 개선 동의 여부는 프로젝트 기록과 같이 지운다(예전 "삭제를 요청할 때까지"를 바로잡음) | `sqlalchemy_project_data_store.py`(`_TABLES`) |
| 회원 정보는 탈퇴할 때까지(예전 "삭제를 요청할 때까지"를 바로잡음). 6절 "화면에 탈퇴 기능이 없어요"를 지웠다. 프로젝트 하나만 지우는 화면 기능은 아직 없어 메일 요청으로 둔다 | 위 탈퇴 기능. 화면에 프로젝트 삭제 호출 없음(`frontend/lib/editing.ts`) |
| 만 14세 미만은 가입할 수 없다. 로그인 화면에서 확인하고 저장하지 않는다 | `frontend/components/screens/LoginScreen.tsx`(체크해야 구글·카카오 버튼이 켜진다, 서버 저장 없음). 사용자 결정(2026-12-21) |
| 개인정보 보호 담당: "컷픽 개인정보 보호 담당", 연락처는 기존 문의 메일 | 사용자 결정(2026-12-21). `frontend/lib/brand.ts`의 `CONTACT_EMAIL`은 바꾸지 않았다(privacy@ 주소 라우팅 전) |
| 쿠키 `cutpick_oauth_verifier`(10분): 구글 로그인 보안 확인(PKCE). 카카오 로그인 때도 만들어지지만 쓰지 않는다 | PR #189 `auth_router.py`(`VERIFIER_COOKIE`, `STATE_SECONDS = 600`, 제공자와 상관없이 state와 함께 설정·삭제), `google_oauth.py`(S256), `kakao_oauth.py`(쓰지 않음). PR #189 머지 뒤에야 실제로 생긴다 |

남은 것: 이 변경은 2026-12-28 시행이지만 화면 문장은 머지하는 날부터 보인다(공지 기간 동안 변경 이력 줄이 시행일을 알린다). 탈퇴·파기 뒤에도 DB 백업에는 최대 30일 남는다(5절 기존 문장).

AI 개선용 사본(2026-12-27 코드 확인): 코드에는 AI 개선용으로 따로 보관하는 사본이 없다. AI 개선에 쓰는 자료는 프로젝트 행의 동의 칸(`editing_projects.training_consent`·`training_consent_at`·`training_consent_withdrawn_at`), 평가 행(`editing_short_feedback`), R2 `projects/{id}/` 아래 영상뿐이다. 관리자 평가 보고(`backend/apps/admin/adapter/outbound/readers/sql_feedback_reader.py`, `consent_only`)는 이 행을 그 자리에서 읽기만 하고 복사하지 않는다. 동의 철회(`SetTrainingConsentService`, `backend/apps/editing/app/use_cases/project_use_cases.py` 440줄)는 동의 칸만 바꾸고 다른 저장 위치를 지우지 않는데, 지울 사본이 없기 때문이다. R2 키는 모두 `projects/{id}/` 아래다(`project.py` `source_key`·`artifact_key`, 사진 `inputs/`도 `artifact_key`를 거친다). 작업자는 백엔드가 준 presigned URL로만 올린다. `loop/evals`는 비어 있다(`.gitkeep`만). 탈퇴(`account_use_cases.py` `_delete`)는 `EditingAccountEraser`를 거쳐 `erasure_use_cases.py`(`_erase`: R2 `projects/{id}/` 삭제)와 `sqlalchemy_project_data_store.py`(`_TABLES` 18~23줄: 평가·다운로드·작업·프로젝트 행)를 지운다. 그래서 동의 여부와 평가, 영상은 탈퇴 때 함께 지워진다. `backend/tests/integration/identity/test_delete_account_api.py`(`test_withdraw_deletes_account_and_projects_and_clears_cookie`)가 평가 행과 R2 `projects/{id}/` 삭제를 확인한다(2026-12-27 `pytest -q tests/integration/identity/test_delete_account_api.py` 5개 통과). 코드 밖에서 운영자가 손으로 내려받은 사본은 코드로 확인할 수 없다. 화면 2절 "평가용으로 따로 보관한 사본이 있으면 지워요"는 지금 사본이 없어 지킬 일이 없는 문장이다. 평가 세트를 따로 만드는 기능을 넣을 때 탈퇴·철회 삭제도 함께 넣어야 한다.

확인(main 병합 뒤 다시): `npm run typecheck`, `scripts/check.sh` 통과. 로컬 `next dev`로 로그인 화면(체크 전·후)과 `/privacy` 3·5·6절을 찍어 봤다.
