# 개인정보 내부 관리계획

허브: [루트 CLAUDE.md](../../CLAUDE.md)

상태: 초안(2026-12-21). 법률 자문이 아니라 운영 문서다. 보호책임자·2단계 인증·백업·보유기간·토큰 교체·컨테이너는 사용자가 2026-12-21 추천안대로 정했다. "적용 예정"은 정했지만 아직 코드·설정에 없는 것, `[결정 대기]`는 아직 정하지 않은 것, "원문 확인 필요"는 법령 원문(law.go.kr)과 대조하지 못한 것이다.

## 0. 범위와 전제
- 대상: 컷픽(CutPick) 서비스가 처리하는 회원·이용 기록·업로드 미디어. 개인이 운영하고 사업자등록은 없다.
- 시스템: 집 WSL PC 한 대(백엔드·Postgres·GPU 작업자, Cloudflare Tunnel로 공개), 화면은 Vercel, 미디어와 DB 백업은 Cloudflare R2.
- 사람: 운영자 1명. 관리자는 운영 `backend/.env`의 `ADMIN_EMAILS`에 있는 구글 계정이다. AI 에이전트(Claude Code, Codex)가 저장소에서 일한다.
- 근거: 개인정보 보호법 제29조, 개인정보의 안전성 확보조치 기준(개인정보보호위원회 고시) 제4조~제12조. 정보주체 1만 명 미만 소상공인·개인은 내부 관리계획을 생략할 수 있다(고시 제4조 제1항 단서, 원문 확인 필요). 그래도 사고 때 무엇을 했는지 보여 줄 기록이 필요해 스스로 둔다.
- 항목 순서는 고시 제4조 제1항 각 호를 따랐다(호 번호와 문구는 원문 확인 필요).
- 처리하는 정보의 근거는 `docs/review-verification/privacy-policy.md`, 화면 문장은 `frontend/components/screens/PrivacyScreen.tsx`다. 이 문서와 처리방침이 다르면 처리방침을 기준으로 이 문서를 고친다.

## 1. 개인정보 보호책임자
| 항목 | 값 |
|---|---|
| 보호책임자 | 컷픽 개인정보 보호 담당(부서명으로 둔다. 처리방침은 지금 "컷픽"과 임시 문의 메일이라 고쳐야 한다) |
| 연락처 | privacy@cutpick.co.kr(Cloudflare 메일 라우팅으로 운영자 메일에 전달. 라우팅 설정은 사용자가 한다) |
| 개인정보취급자 | 보호책임자 본인 1명. AI 에이전트는 취급자가 아니라 도구로 보고, 7절의 규칙으로 묶는다 |

보호책임자가 하는 일: 이 계획을 1년에 한 번 이상 다시 보고, 2~9절의 기록부를 관리하고, 사고 때 `docs/design/privacy-breach-response.md`를 따른다.

## 2. 처리하는 개인정보와 시스템
| 정보 | 저장 위치 | 보관 | 지우는 방법 |
|---|---|---|---|
| 회원: 제공자 식별값, 이름, 확인된 이메일 | Postgres `identity_users` | 탈퇴할 때까지, 1년 미접속이면 파기(적용 예정) | 화면의 탈퇴 버튼으로 즉시 삭제(적용 예정). 그 전까지는 요청 시 `backend/scripts/delete_user.py`(만드는 중) |
| 로그인 세션(토큰은 SHA-256 해시만) | `auth_sessions` | 30일 | 로그아웃 즉시, 만료 행은 매일 `prune_expired_records.py` |
| 프로젝트·작업 기록(받아쓰기, 요청문 포함) | `editing_projects`, `editing_jobs`, `editing_short_downloads` | 90일(적용 예정. 지금은 지우는 코드가 없다) | 90일 정리(적용 예정), 회원 삭제와 함께 |
| 평가 메모 | `editing_short_feedback` | 메모 90일(평가·이유는 남김) | `prune_expired_records.py` |
| 서비스 이용 기록(IP 앞부분, IP HMAC, UA 200자, 국가, 경로) | `access_logs` | 90일 | `prune_expired_records.py` |
| 관리자 열람 기록 | `admin_audit_logs` | 2년 | `prune_expired_records.py` |
| 인스타 자동 답장 기록(보낸 사람 id, 댓글·메시지 id) | `instagram_auto_replies` | 30일 | `prune_expired_records.py`가 매일 지운다(PR #183), 처리방침 2·3·5절(PR #184) |
| 업로드 영상·사진, 결과물, 얼굴 썸네일 | R2 `projects/` | 14일 | R2 수명 규칙(`backend/scripts/setup_r2_bucket.py`) |
| DB 백업 | 로컬 `~/Backups/cutpick-db`, R2 `backups/db/` | 로컬 14개, R2 30일 | `backup_db.sh`의 정리, R2 수명 규칙(30일 자동 삭제) |
| 서버 오류 기록 | 도커 로그 | 재배포까지(상한 없음) | `docs/plans/ops-readiness-2026-12.md` P2 |

외부로 가는 것(처리 위탁·국외 이전)은 처리방침 4절과 `docs/review-verification/privacy-policy.md` 3절에 있다: Anthropic, Vercel, Cloudflare, jsDelivr. 새 업체를 붙이면 처리방침부터 고친다.

## 3. 접근 권한 관리
- 권한은 둘뿐이다: 관리자(`ADMIN_EMAILS`), 운영 PC 로그인(SSH·WSL). 둘 다 보호책임자 본인만 갖는다.
- 관리자 권한을 주거나 바꾸거나 없앨 때는 운영 `.env`를 고치기 전에 아래 기록부에 한 줄을 쓴다. 기록은 3년 보관한다(고시 제5조, 원문 확인 필요).
- 사람이 그만두거나 역할이 바뀌면 그날 권한을 없애고 그 사람의 세션을 지운다.
- 기록부 위치: 비밀번호 관리자 메모(저장소 밖에 두고, 저장소에는 이메일을 쓰지 않는다. 2026-12-21 추천안대로)

권한 기록부:
| 날짜 | 구분(부여·변경·말소) | 대상 계정(가린 이메일) | 권한 | 사유 | 처리자 |
|---|---|---|---|---|---|
| 2026-12-16 | 부여 | (기록부에 가린 이메일로) | 관리자(`ADMIN_EMAILS`) | 관리자 화면 도입 | 보호책임자 |

## 4. 접근 통제
- 관리자 화면은 서버가 매 요청 `ADMIN_EMAILS`를 검사한다(`backend/core/matrix/grid_zion_session_manager.py`). 화면 숨김은 보조다.
- 관리자 구글 계정은 2단계 인증이 필수다(2026-12-21 결정). 켠 날을 3절 기록부에 적고, 2단계 인증이 없는 계정은 `ADMIN_EMAILS`에 넣지 않는다.
- 운영 PC 밖에서 들어오는 길은 Cloudflare Tunnel뿐이다. 운영 Postgres 포트를 공유기나 터널로 열지 않는다.
- 운영 DB에 직접 들어갈 때(SSH, `docker exec cutpick-postgres-1 psql`) 아래 직접 접속 기록부에 사유와 시각을 남긴다. 조회만 할 때도 쓴다.
- 읽기 전용 역할은 `backend/scripts/apply_readonly_role.sh`로 만든다. 조회는 이 역할로 한다.

직접 접속 기록부:
| 시작 시각 | 끝 시각 | 경로(SSH, docker exec psql 등) | 사유 | 본 표·바꾼 것 | 처리자 |
|---|---|---|---|---|---|
| | | | | | |

## 5. 암호화
| 대상 | 방법 | 상태 |
|---|---|---|
| 전송 | 화면(Vercel)과 API(Cloudflare Tunnel) 모두 HTTPS. R2는 presigned HTTPS 주소 | 적용 |
| 로그인 세션 | 쿠키 값은 서버에 SHA-256 해시만 저장 | 적용 |
| IP | 원래 IP는 저장하지 않고 앞부분(IPv4 /24, IPv6 /48)과 HMAC-SHA256(`ACCESS_LOG_IP_KEY`) | 적용 |
| 비밀 값 | 운영 `.env` 파일, 저장소에 올리지 않음 | 적용 |
| DB 백업 | age 공개키로 암호화한 뒤 로컬과 R2에 둔다. 개인키는 PC 밖(오프라인)에 보관한다. 지금은 평문 `pg_dump`다 | 적용 예정 |

비밀번호는 받지 않는다(구글·카카오 로그인만). 주민등록번호 등 고유식별정보도 받지 않는다.

### 5.1 비밀 값 교체
| 값 | 주기 | 방법 |
|---|---|---|
| `WORKER_TOKEN`(백엔드·작업자 공유 토큰 1개, 지금 구조 유지) | 평시 6개월마다, 유출 의심 시 즉시 | 새 난수 `python3 -c "import secrets;print(secrets.token_urlsafe(32))"` → 운영 `backend/.env`와 작업자 `.env`에 같은 값 → 백엔드·작업자 재시작 → 작업자가 claim하는지 확인 |
| 메타(인스타) 시스템 사용자 토큰(만료 없음) | 90일마다 수동, 유출 의심 시 즉시 | Meta 비즈니스 설정에서 새 토큰 발급 → 쓰는 `.env` 교체 → 옛 토큰 폐기. 교체 알림은 구현 예정 |

바꾼 날은 3절 권한 기록부에 "변경"으로 적는다(값은 적지 않는다). 사고 때 교체할 전체 목록은 `docs/design/privacy-breach-response.md` 2절.

## 6. 접속기록 보관과 점검
- `admin_audit_logs`: 관리자가 개인정보를 열람·원문 보기한 기록. 2년 보관(고시 제8조는 1년 이상, 5만 명 이상이거나 민감정보면 2년. 원문 확인 필요).
- `access_logs`: 서비스 이용 기록. 90일.
- 월 1회 점검(매월 첫 주, 보호책임자):
  1. 관리자 화면 `/admin/security`에서 지난 한 달 "높음" 등급(R4 나, R5)을 본다. 처음 보는 `ip_prefix`면 그 행의 최근 요청을 연다.
  2. `admin_audit_logs`에서 지난 한 달 행을 세고, 이메일 원문 보기(`reveal_email`)가 내가 한 것인지 확인한다. 기억나지 않는 행이 있으면 사고 의심으로 `docs/design/privacy-breach-response.md` 1단계를 시작한다.
  3. 4절 직접 접속 기록부와 3절 권한 기록부가 실제와 맞는지 본다.
  4. 아래 점검 기록부에 한 줄을 쓴다.

점검 기록부:
| 점검일 | 기간 | `/admin/security` 높음 건수 | 감사 기록 행 수 | 이상 여부·조치 | 점검자 |
|---|---|---|---|---|---|
| | | | | | |

## 7. 악성프로그램 방지
- Windows 호스트: Microsoft Defender 실시간 보호를 켜 두고, Windows 업데이트를 자동으로 받는다. GPU 드라이버만 업데이트에서 뺀다(`docs/plans/ops-readiness-2026-12.md` P1).
- WSL·컨테이너: 운영 이미지는 CI가 만든 것만 쓴다(`.claude/skills/deploy-check/SKILL.md`). 출처 모를 스크립트를 운영 PC에서 실행하지 않는다.
- Watchtower(자동 이미지 갱신)를 없애고 배포는 사람이 정한 커밋 이미지로만 한다. 백엔드 컨테이너는 root가 아닌 사용자로 돌린다(둘 다 적용 예정).
- 월 1회 점검 때 Defender 최근 검사 결과를 함께 본다.

## 8. 물리적 안전조치
- 운영 PC는 집 안 한 곳에 둔다. 자리를 비우면 Windows 화면을 잠근다(Win+L). 화면 보호기 잠금을 짧게(예: 5분) 둔다.
- 백업이 담긴 외장 저장장치를 쓰면 집 밖으로 가져가지 않는다.
- 운영 PC를 버리거나 넘길 때 디스크를 지운다(`docs/plans/server-wsl-migration.md`의 정리 절차를 함께 본다).

## 9. 재해·재난 대비
- 매일 백업: `backend/scripts/backup_db.sh`(systemd 타이머 `cutpick-db-backup.timer`). 로컬 14개, R2 `backups/db/` 30일.
- 되살리기: `backend/scripts/restore_db.sh`. 기본은 임시 컨테이너에 되살려 표마다 행 수를 찍는다(운영 무관).
- 복원 연습: 2026-12-31에 R2의 가장 최근 백업으로 `restore_db.sh r2:backups/db/<이름>`을 돌려 행 수를 확인한다. 그 뒤로는 주 1회 임시 컨테이너 복원 검사를 자동으로 돌린다(적용 예정). 백업이 암호화되면 복원에 오프라인 개인키가 필요하다. 결과는 검증 기록에 실제 한 것만 쓴다.
- 백업 전용 R2 토큰을 앱 키와 분리한다(적용 예정, 토큰 발급은 사람). 그 전까지는 앱 키로 백업을 지울 수 있다(`docs/plans/ops-readiness-2026-12.md` P1 "백업·비밀 값").

## 10. 파기
- 자동: R2 `projects/` 14일, DB 백업 R2 30일·로컬 14개, `prune_expired_records.py`가 매일 백업 뒤 방문 로그 90일, 만료 세션, 관리자 열람 기록 730일, 평가 메모 90일을 지운다.
- 1년 미접속 계정과 90일 지난 프로젝트 기록(받아쓰기·요청문)은 자동으로 지운다(적용 예정).
- 탈퇴: 화면의 탈퇴 버튼으로 즉시 지운다(적용 예정).
- 요청: 탈퇴 버튼이 생기기 전에는 회원이 삭제를 요청하면 10일 안에 `backend/scripts/delete_user.py`로 지우고(만드는 중), 처리한 날과 가린 이메일을 아래 기록부에 쓴다. 지운 행은 DB 백업에 최대 30일 남는다(처리방침에 적혀 있음).
- 파기 기록부:

| 요청일 | 처리일 | 대상(가린 이메일) | 지운 범위(DB, R2) | 처리자 |
|---|---|---|---|---|
| | | | | |

## 11. 출력·복사
- DB 덤프는 `~/Backups/cutpick-db`와 R2 `backups/db/` 밖으로 복사하지 않는다. 개인 노트북, 메신저, 클라우드 드라이브에 올리지 않는다.
- 관리자 화면의 고객 목록을 내려받거나 화면을 찍어 공유하지 않는다. 필요하면 가린 이메일만 쓴다.
- 운영 데이터를 개발 DB에 붙여 시험하지 않는다.
- 이슈·PR·커밋·문서·슬랙에 이메일 원문이나 사용자 이름을 쓰지 않는다.

## 12. 교육
- 운영자 본인: 1년에 한 번 이 문서, 처리방침, `docs/design/privacy-breach-response.md`를 다시 읽고 6절 점검 기록부에 "교육" 줄을 남긴다. 개인정보보호위원회 개인정보 포털(privacy.go.kr)의 온라인 교육을 들으면 함께 적는다.
- AI 에이전트: 저장소 규칙으로 묶는다.
  - `.env` 계열 파일은 읽지 않는다. `.claude/settings.json`의 `deny`가 `Read(.env)`, `Read(.env.local)`, `Read(.env.*.local)`, `Read(.env.development)`, `Read(.env.test)`, `Read(.env.production)`을 막는다.
  - 비밀 값 읽기·쓰기, 운영 DB 조작, 서비스 재시작은 먼저 사람에게 묻는다(`.claude/rules/orchestrator.md` 규칙).
  - 통과하려고 검사를 약화하지 않는다(루트 `CLAUDE.md` 규칙).
  - 운영 DB를 볼 때는 읽기 전용 역할로만 본다(4절).

## 13. 사람이 정할 것
1. 보호책임자 이름(1절)
2. 기존 관리자 계정 첫 줄을 권한 기록부에 적기(운영자)

2026-12-21에 정한 것 중 처리방침(`frontend/components/screens/PrivacyScreen.tsx`)에 반영할 것: 보호책임자 부서명·연락처, 프로젝트 기록 90일, 1년 미접속 파기, 탈퇴 버튼. 적용 예정 기능이 실제로 들어간 뒤 고친다.
