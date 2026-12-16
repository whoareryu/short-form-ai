#!/usr/bin/env bash
# 운영 백엔드 컨테이너 시작 명령(backend/docker-compose.prod.yml의 command).
# 적용할 마이그레이션이 있을 때만 먼저 pg_dump -Fc로 DB를 떠 두고, 그다음 alembic upgrade head와 uvicorn을 띄운다.
# 덤프가 실패하면 업그레이드하지 않고 0이 아닌 값으로 끝난다(compose가 다시 띄우며 같은 검사를 되풀이한다).
# 덤프 위치: 컨테이너 /backups/pre-migrate = 호스트 ~/Backups/cutpick-db/pre-migrate (파일 이름 시각은 UTC, 자동으로 지우지 않는다)
# 되살리기: backend/scripts/restore_db.sh <덤프 파일>
set -euo pipefail
cd "$(dirname "$0")/.."

DIR="${PRE_MIGRATE_DIR:-/backups/pre-migrate}"

# alembic current는 지금 리비전이 head면 "(head)"를 붙인다. 빈 DB는 아무것도 찍지 않는다
current=$(alembic current)
if grep -q "(head)" <<< "$current"; then
  echo "적용할 마이그레이션 없음: $current"
else
  echo "적용할 마이그레이션 있음(현재: ${current:-없음}, head: $(alembic heads)). 먼저 덤프한다"
  mkdir -p "$DIR"
  rev="${current%% *}"
  out="$DIR/pre-migrate-$(date -u +%Y%m%d-%H%M%SZ)-${rev:-empty}.dump"
  # DATABASE_URL의 SQLAlchemy 드라이버 표기(+psycopg)를 떼어 libpq 주소로 쓴다
  pg_dump -Fc -d "${DATABASE_URL/+psycopg/}" -f "$out.part" || {
    rm -f "$out.part"
    echo "덤프 실패. 마이그레이션을 적용하지 않고 멈춘다" >&2
    exit 1
  }
  mv "$out.part" "$out"
  chown --reference="$DIR" "$out" 2>/dev/null || true  # 컨테이너는 root라 호스트 폴더 주인에게 넘긴다
  echo "덤프: $out ($(du -h "$out" | cut -f1))"
fi

alembic upgrade head
# 요청 기록은 access_logs(쿼리 제외)가 맡는다. uvicorn 접근 로그는 쿼리째 남겨 OAuth 콜백의 일회용 code·state가 남으므로 끈다
exec uvicorn main:app --host 0.0.0.0 --port 8000 --no-access-log
