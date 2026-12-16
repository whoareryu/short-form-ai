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
| 관리자 열람 기록 2년 | `docs/design/admin-dashboard.md`(법률 확인 필요로 적힘, 지우는 코드 없음) |

## 2. 같이 고친 화면 문구
- 로그인 화면의 "이름과 이메일만 받고, 영상은 14일 뒤 자동으로 지워져요"는 사실과 달랐다. 그래서 "계정의 이름과 이메일을 받고, 올린 영상·사진은 14일 뒤 자동으로 지워져요"로 고치고 처리방침 링크를 붙였다.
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

## 4. 확인
- `npm run typecheck` 통과. 로컬 `next dev`에서 `/privacy`를 390·1440 크기로 찍어 봤다.
- `scripts/check.sh` 통과.
