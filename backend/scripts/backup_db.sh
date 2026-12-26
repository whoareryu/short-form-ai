#!/usr/bin/env bash
# 운영 Postgres(cutpick-postgres-1)를 pg_dump 사용자 지정 형식으로 떠서 age 공개키로 암호화해 로컬 폴더에 두고 R2 backups/db/에도 올린다.
# 사용: backend/scripts/backup_db.sh [저장 폴더]   (기본 ~/Backups/cutpick-db, 로컬은 최근 KEEP개만 남김)
# 암호화: BACKUP_AGE_RECIPIENT(age 공개키 age1...). 환경 변수가 없으면 backend/.env(ENV_FILE)의 같은 줄을 읽는다.
#   결과는 app-<시각>.dump.age 하나뿐이고 평문 덤프는 남기지 않는다. 되살릴 때는 개인키 파일이 필요하다(restore_db.sh).
#   수신자가 비었거나 age가 없으면: 평문 app-<시각>.dump를 로컬에만 남기고 R2에는 올리지 않으며 scripts/notify.sh로 크게 알린다(백업은 계속)
# R2 업로드는 운영 백엔드 컨테이너(cutpick-backend-1) 안에서 그 R2 값과 클라이언트로 한다. 컨테이너가 없으면 실패로 끝난다.
#   올린 뒤 R2 backups/db/에서 30일 지난 것을 지운다(scripts/prune_r2_backups.py)
# 매일 실행: backend/deploy/cutpick-db-backup.timer(systemd). 끝에 보관 기간이 지난 기록(방문 로그 90일, 만료된 로그인 세션, 관리자 열람 기록 2년)을 지운다
# 되살리기: backend/scripts/restore_db.sh <파일 | r2:backups/db/<이름>> (기본은 임시 컨테이너 확인, 운영은 --into-prod)
# 주 1회 복원 검사: backend/scripts/restore_check.sh(backend/deploy/cutpick-db-restore-check.timer)
set -euo pipefail
umask 077  # 덤프(사용자 개인정보)는 이 계정만 읽게 만든다

here="$(cd "$(dirname "$0")" && pwd)"
DIR="${1:-$HOME/Backups/cutpick-db}"
KEEP="${KEEP:-14}"
CONTAINER="${CONTAINER:-cutpick-postgres-1}"
DOCKER="${DOCKER:-docker}"
BACKEND="${BACKEND:-cutpick-backend-1}"
AGE="${AGE:-age}"
ENV_FILE="${ENV_FILE:-$here/../.env}"
NOTIFY="${NOTIFY:-$here/../../scripts/notify.sh}"

env_value() {  # $1 = 키. 환경 변수가 먼저, 없으면 ENV_FILE의 마지막 KEY=값(따옴표는 벗긴다)
  local v="${!1:-}"
  if [ -z "$v" ] && [ -f "$ENV_FILE" ]; then
    v=$(sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1)
    v="${v%\"}"; v="${v#\"}"; v="${v%\'}"; v="${v#\'}"
  fi
  printf '%s' "$v"
}

alert() {  # 백업은 멈추지 않고 사람에게 알린다
  echo "경고: $1" >&2
  [ -x "$NOTIFY" ] && "$NOTIFY" "CutPick DB 백업 경고" "$1" || true
}

mkdir -p "$DIR"
stamp="app-$(date +%Y%m%d-%H%M%S).dump"
tmp="$DIR/$stamp.part"
trap 'rm -f "$tmp" "$tmp.age"' EXIT

"$DOCKER" exec "$CONTAINER" pg_dump -U app -d app -Fc > "$tmp"
# 덤프가 온전한지 목차를 읽어 확인한다(깨졌으면 여기서 멈추고 이전 백업은 지우지 않는다)
"$DOCKER" exec -i "$CONTAINER" pg_restore -l < "$tmp" | grep -q "TABLE DATA public editing_projects"

recipient=$(env_value BACKUP_AGE_RECIPIENT)
encrypted=0
if [ -z "$recipient" ]; then
  alert "BACKUP_AGE_RECIPIENT가 비어 있어 덤프를 암호화하지 못했다. 평문 백업을 로컬에만 남기고 R2에는 올리지 않았다(backend/.env에 age 공개키를 넣는다)"
elif ! command -v "$AGE" > /dev/null 2>&1; then
  alert "age 실행 파일($AGE)이 없어 덤프를 암호화하지 못했다. 평문 백업을 로컬에만 남기고 R2에는 올리지 않았다(sudo apt install age)"
else
  "$AGE" -r "$recipient" -o "$tmp.age" "$tmp"
  rm -f "$tmp"
  out="$DIR/$stamp.age"
  mv "$tmp.age" "$out"
  encrypted=1
fi
if [ "$encrypted" = 0 ]; then
  out="$DIR/$stamp"
  mv "$tmp" "$out"
fi
echo "백업: $out ($(du -h "$out" | cut -f1))"

if [ "$encrypted" = 1 ]; then
  # R2에 올린다(stdin으로 흘려보낸다). 실패하면 0이 아닌 값으로 끝나지만 로컬 백업은 이미 남았다
  key="backups/db/$(basename "$out")"
  "$DOCKER" exec -i "$BACKEND" python -c '
import sys
from apps.editing.adapter.outbound.storage.r2_object_storage import create_r2_client
from core.matrix.grid_keymaker_secret_manager import get_settings
s = get_settings()
c = create_r2_client(s.r2_endpoint_url, s.r2_access_key_id, s.r2_secret_access_key.get_secret_value())
c.upload_fileobj(sys.stdin.buffer, s.r2_bucket, sys.argv[1])
' "$key" < "$out"
  echo "R2: $key"
fi

# 오래된 로컬 백업 정리: 평문·암호화를 함께 이름순(=시간순)으로 세어 최근 KEEP개만 남긴다
shopt -s nullglob
mapfile -t dumps < <(printf '%s\n' "$DIR"/app-*.dump "$DIR"/app-*.dump.age | sort)
shopt -u nullglob
for ((i = 0; i < ${#dumps[@]} - KEEP; i++)); do
  rm -f "${dumps[$i]}"
  echo "지움: ${dumps[$i]}"
done

# R2와 DB 정리. 하나가 실패해도 다른 하나는 돌리고, 실패가 있으면 0이 아닌 값으로 끝난다
status=0
# R2 backups/db/에서 30일 지난 것(평문 업로드를 하지 않은 날에도 돈다)
"$DOCKER" exec "$BACKEND" python -m scripts.prune_r2_backups || status=1
# 보관 기간이 지난 기록을 지운다(백업 뒤라 지운 행도 오늘 덤프에 남아 있다). 한 종류가 실패해도 나머지는 지운다
"$DOCKER" exec "$BACKEND" python -m scripts.prune_expired_records || status=1
exit "$status"
