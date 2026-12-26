#!/usr/bin/env bash
# backup_db.sh·start.sh가 뜬 덤프(pg_dump -Fc)를 되살린다.
# 사용: backend/scripts/restore_db.sh [--into-prod] [--identity 개인키 파일] <로컬 파일 | r2:backups/db/<이름>>
#   .age로 끝나면(backup_db.sh가 암호화한 백업) age 개인키로 풀어 쓴다: --identity 또는 AGE_IDENTITY_FILE.
#   평문 백업(.dump, 암호화 전 백업과 수신자 없이 뜬 백업)도 그대로 되살린다
#   기본: 임시 Postgres 16 컨테이너(이미지는 운영 compose와 같은 태그@digest)에 되살려 표마다 행 수를 찍고 컨테이너를 지운다(운영은 건드리지 않는다)
#   --into-prod: 확인 질문 뒤 운영 컨테이너(cutpick-postgres-1)에 pg_restore --clean --if-exists
# R2에서 받을 때는 backup_db.sh처럼 운영 백엔드 컨테이너(cutpick-backend-1) 안의 R2 값과 클라이언트를 쓴다.
set -euo pipefail
umask 077  # 받거나 푼 덤프(개인정보)는 이 계정만 읽게 만든다

here="$(cd "$(dirname "$0")" && pwd)"
DOCKER="${DOCKER:-docker}"
CONTAINER="${CONTAINER:-cutpick-postgres-1}"
BACKEND="${BACKEND:-cutpick-backend-1}"
AGE="${AGE:-age}"
# 운영 compose의 postgres 이미지(태그@digest)를 그대로 쓴다. 못 읽으면 postgres:16
COMPOSE_FILE="${COMPOSE_FILE:-$here/../docker-compose.prod.yml}"
IMAGE="${IMAGE:-$(sed -n 's/^ *image: *\(postgres:[^ ]*\) *$/\1/p' "$COMPOSE_FILE" 2> /dev/null | head -n 1)}"
IMAGE="${IMAGE:-postgres:16}"

usage="사용: restore_db.sh [--into-prod] [--identity 개인키 파일] <로컬 파일 | r2:backups/db/<이름>>"
prod=0
identity="${AGE_IDENTITY_FILE:-}"
while [ $# -gt 0 ]; do
  case "$1" in
    --into-prod) prod=1; shift ;;
    --identity) identity="${2:?$usage}"; shift 2 ;;
    *) break ;;
  esac
done
src="${1:?$usage}"

temp=""
file="$src"
download=""
plain=""
cleanup() {
  [ -n "$temp" ] && "$DOCKER" rm -f "$temp" > /dev/null 2>&1
  [ -n "$download" ] && rm -f "$download"
  [ -n "$plain" ] && rm -f "$plain"
  return 0
}
trap cleanup EXIT

if [[ "$src" == r2:* ]]; then
  key="${src#r2:}"
  download=$(mktemp --suffix=".${key##*.}")
  file="$download"
  "$DOCKER" exec -i "$BACKEND" python -c '
import sys
from apps.editing.adapter.outbound.storage.r2_object_storage import create_r2_client
from core.matrix.grid_keymaker_secret_manager import get_settings
s = get_settings()
c = create_r2_client(s.r2_endpoint_url, s.r2_access_key_id, s.r2_secret_access_key.get_secret_value())
c.download_fileobj(s.r2_bucket, sys.argv[1], sys.stdout.buffer)
' "$key" > "$file"
  echo "R2에서 받음: $key ($(du -h "$file" | cut -f1))"
fi
[ -s "$file" ] || { echo "덤프 파일이 없거나 비었다: $src" >&2; exit 1; }

if [[ "$src" == *.age ]]; then
  [ -n "$identity" ] || { echo "암호화된 백업이다. --identity 또는 AGE_IDENTITY_FILE로 age 개인키 파일을 준다" >&2; exit 1; }
  [ -r "$identity" ] || { echo "개인키 파일을 읽을 수 없다: $identity" >&2; exit 1; }
  command -v "$AGE" > /dev/null 2>&1 || { echo "age 실행 파일($AGE)이 없다(sudo apt install age)" >&2; exit 1; }
  plain=$(mktemp --suffix=.dump)
  "$AGE" -d -i "$identity" -o "$plain" "$file"
  echo "복호화함: $src"
  file="$plain"
fi

counts() {  # $1 = 컨테이너. public 스키마의 표마다 행 수
  local t
  for t in $("$DOCKER" exec "$1" psql -U app -d app -Atc "select tablename from pg_tables where schemaname = 'public' order by 1"); do
    printf '%-28s %s\n' "$t" "$("$DOCKER" exec "$1" psql -U app -d app -Atc "select count(*) from \"$t\"")"
  done
}

if [ "$prod" = 1 ]; then
  echo "운영 DB($CONTAINER)를 $src 내용으로 덮어쓴다(--clean --if-exists). 먼저 backup_db.sh로 지금 상태를 떠 두고 백엔드를 멈추기를 권한다."
  read -r -p "계속하려면 yes를 입력: " answer
  [ "$answer" = yes ] || { echo "멈춤"; exit 1; }
  "$DOCKER" exec -i "$CONTAINER" pg_restore -U app -d app --clean --if-exists < "$file"
  echo "운영에 되살림: $src"
  counts "$CONTAINER"
  exit 0
fi

temp="cutpick-restore-check-$$"
"$DOCKER" run -d --name "$temp" -e POSTGRES_USER=app -e POSTGRES_DB=app -e POSTGRES_HOST_AUTH_METHOD=trust "$IMAGE" > /dev/null
# 초기화 중에는 소켓으로만 받으므로 TCP로 확인해야 본 서버가 뜬 뒤다
for _ in $(seq 60); do
  "$DOCKER" exec "$temp" pg_isready -q -h 127.0.0.1 -U app -d app && break
  sleep 1
done
"$DOCKER" exec -i "$temp" pg_restore -U app -d app --no-owner --exit-on-error < "$file"
echo "임시 컨테이너 $temp 에 되살림: $src"
counts "$temp"
