# 검증 기록: 개인정보처리방침 초안(/privacy)의 근거

허브: [루트 CLAUDE.md](../../CLAUDE.md)

2026-12-16, 개발 폴더. 법률 검토 전 초안이다.
- 운영자 이름 "컷픽"과 문의 메일은 사용자가 정했다. 문의 메일은 임시다.
- 예전 초안 PR #27(12-15 닫힘)을 바탕으로, 지금 코드에서 다시 확인한 사실만 화면에 적었다.
- 확인하지 못한 값은 화면에 빨간 `[확인 필요]`로 남겼다.

## 1. 코드에서 확인한 사실(화면 문장의 근거)
| 화면 문장 | 근거 |
|---|---|
| 로그인으로 받는 값: 제공자 식별값, 이름, 확인된 이메일 | `backend/apps/identity/adapter/outbound/orms/user_orm.py`. 구글은 `email_verified`일 때만(`oauth/google_oauth.py`), 카카오는 `is_email_valid`·`is_email_verified`일 때만(`oauth/kakao_oauth.py`) |
| 초대 목록 밖 계정은 저장하지 않는다 | `backend/apps/identity/app/use_cases/auth_use_cases.py`(`ALLOWED_EMAILS` 검사가 사용자 행보다 먼저) |
| 쿠키 `cutpick_session` 30일, 서버에는 해시만 | `backend/core/matrix/grid_zion_session_manager.py`, `grid_keymaker_secret_manager.py` |
| 만료 세션 행을 자동으로 지우지 않는다 | 같은 파일. 삭제는 로그아웃(`revoke_session`)뿐 |
| 브라우저 저장소 두 값은 서버로 보내지 않는다 | `frontend/lib/theme.ts`, `components/landing/IntroPlayer.tsx` |
| 얼굴 특징값은 저장하지 않는다. 썸네일과 위치는 저장한다 | `worker/faces/persons.py`(`faces.json`에 벡터 없음), `runner/handlers/preprocess.py`(`persons/pN.jpg`, 임시 폴더) |
| 영상·사진 14일, DB 백업 30일·로컬 14개 | `backend/scripts/setup_r2_bucket.py`, `backend/scripts/backup_db.sh` |
| DB 기록은 지우는 코드가 없다 | 라우터에 DELETE 경로 없음. `docs/plans/ops-readiness-2026-12.md` P1 |
| Anthropic에 보내는 것: 기본 경로에서 `split`(자막 문장·시각), `scenes`(대표 화면) | `worker/llm/tasks.py`(기본 경로), `worker/.env.example` |
| 사진·요청문(`compose`)은 기본 로컬 | 같은 파일. 운영 `worker/.env`의 `CUTPICK_LLM_ROUTE`는 읽지 않았다 |
| 분석·광고 스크립트 없음, 외부 요청은 jsDelivr 글꼴 | `frontend/package.json`, `frontend/app/layout.tsx` |
| 관리자: 지정 이메일만, 이메일 가림, 원문 보기 기록 | `grid_zion_session_manager.py`(`ADMIN_EMAILS`), `backend/apps/admin/domain/value_objects/masked_email.py`, `admin_router.py`(`reveal_email` 감사). 사유는 선택 입력이라 "사유를 적어야"라고 쓰지 않았다 |
| 관리자 열람 기록 2년 | `docs/design/admin-dashboard.md`. `admin_audit_logs`에 관리자 id, 행동, 대상, 경로, 결과, 시각, 사유를 남긴다(IP는 아직 없음). 지우는 코드 없음 |
| 사진 홍보 영상의 사진(줄인 사본)·요청문, 분위기·스티커 단계의 자막도 설정에 따라 Anthropic으로 갈 수 있다 | `worker/llm/tasks.py`(`ROUTE_DEFAULTS`, `route`), `worke## 3. 국외 이전과 처리 위탁(4절)의 근거
- 계약 이행에 필요한 처리위탁·보관이라 처리방침에 공개하면 별도 동의 없이 옮길 수 있다(개인정보 보호법 제28조의8 제1항 제3호 가목). 제2항 각 호(항목, 국가·시기·방법, 받는 자 이름·연락처, 목적·보유기간, 거부 방법·절차·효과)를 업체마다 표에 적었다. 처리위탁 공개(제26조)도 같은 표로 한다.
- 거부: 문의 메일로 알리면 되지만, 이 업체 없이는 서비스를 줄 수 없어 이용이 어렵다고 적었다.
- Anthropic: 상용 API 입력·출력은 학습에 쓰지 않고 30일 안에 자동 삭제(이용정책 위반 조사 때 최대 2년). 저장은 미국, 처리는 미국·유럽·아시아·호주 일부. 출처: privacy.claude.com 7996866, 7996868, 7996890, anthropic.com/legal/commercial-terms.
- Vercel: 정적 파일은 가까운 CDN 지점, 함수 기본 지역 iad1(미국). 런타임 로그 보관은 요금제별(Hobby 1시간, Pro 1일 등)인데 저장소에서 요금제를 알 수 없어 "Vercel 정책에 따름"으로 썼다. 출처: vercel.com/legal/privacy-policy, vercel.com/docs/logs/runtime.
- Cloudflare: 주로 미국·EEA에 저장. 출처: developers.cloudflare.com/r2/reference/data-location, cloudflare.com/privacypolicy.
- jsDelivr(Volentio JSD Limited, 영국, legal@jsdelivr.com): IP, 브라우저, 리퍼러(도메인), 요청 주소.
- 관리자 열람 기록: 안전성 확보조치 기준 제8조는 접속기록 1년 이상(5만 명 이상이거나 민감정보면 2년)이다. 설계대로 2년으로 적었다.
- 안전성 확보 조치는 코드·설정에서 확인한 것만 적었다. 정보주체 1만 명 미만 소상공인·개인은 내부 관리계획을 생략할 수 있다(고시 제4조 제1항 단서). 화면에는 쓰지 않았다.
- 법령 문구는 비공식 미러(casenote.kr, itwiki.kr)로 확인했고 law.go.kr 대조는 못 했다.

## 4. 사람이 정하거나 확인할 것
1. R2 버킷 위치(화면에 `[확인 필요]`로 남김)
2. 시행일(화면에 남김, 머지하는 날 넣는다)
3. 운영 `CUTPICK_LLM_ROUTE` 값. 화면은 다른 단계도 갈 수 있다고 넓게 고지했다
4. Vercel 요금제(런타임 로그 보관 기간이 달라진다)
5. 개인정보 보호책임자 실명 기재 여부(제30조 제1항 6호는 성명 또는 부서명과 연락처. 지금은 "컷픽"과 문의 메일)
6. 관리자 열람 기록 2년 뒤 지우는 코드가 아직 없다. 만료 세션 행 정리도 없다
7. 관리자 기록에 접속 IP를 아직 남기지 않는다
8. 법령 문구 law.go.kr 대조
9. 정한 것(2026-12-16, 사용자): 회원 정보·프로젝트 기록은 요청하면 지운다(탈퇴 기능은 나중에). 만 14세 미만 가입 제한 문구는 넣지 않는다. 참고: 만 14세 미만의 개인정보를 처리하려면 법정대리인 동의가 필요하다(개인정보 보호법 제22조의2). 일반에 열 때 다시 본다

지워져요"는 사실과 달랐다. 그래서 "계정의 이름과 이메일을 받고, 올린 영상·사진은 14일 뒤 자동으로 지워져요"로 고치고 처리방침 링크를 붙였다.
- 첫 화면 바닥글과 이용 약관에 처리방침 링크와 문의처를 넣었다.

## 3. 사람이 정하거나 확인할 것(화면의 `[확인 필요]`)
1. R2 버킷 위치, Cloudflare Tunnel과 Vercel의 처리 국가와 보관 기간(Cloudflare·Vercel 대시보드)
2. Anthropic API 데이터 보관 기간
3. 운영 `CUTPICK_LLM_ROUTE` 값(사진·요청문이 Anthropic으로 가는지)
4. ~~회원 정보·프로젝트 기록의 보유 기간 정책~~ → 정함(2026-12-16, 사용자): 요청하면 지운다. 탈퇴 기능은 나중에 만든다. 화면 3절에서 자리표시를 뺐다
5. 서버 접속 기록(컨테이너 로그) 보관 여부와 기간, 쓰는 알림 서비스
6. 위탁 계약·각사 연락처, 국외 이전 동의 방식
7. ~~만 14세 미만 가입 제한~~ → 정함(2026-12-16, 사용자): 가입 제한 문구를 넣지 않는다. 화면 6절에서 자리표시를 뺐다. 참고: 만 14세 미만의 개인정보를 처리하려면 법정대리인 동의가 필요하다(개인정보 보호법 제22조의2). 초대한 사람만 쓰는 지금과 달리, 일반에 열 때는 다시 본다
8. 관리적 보호조치(내부 관리계획 등), 관리자 열람 기록 2년의 법률 확인
9. 시행일

## 5. 확인
- `npm run typecheck` 통과. 로컬 `next dev`에서 `/privacy`를 390·1440 크기로 찍어 봤다.
- `scripts/check.sh` 통과.
- 자리표시를 채운 뒤(2026-12-16): `npm run typecheck`, `harness/checks/check_star.py` 통과. 화면은 눈으로 다시 찍어 보지 않았다.
