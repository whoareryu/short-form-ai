#!/usr/bin/env bash
# 운영 Postgres(cutpick-postgres-1)를 pg_dump 사용자 지정 형식으로 떠서 로컬 폴더에 두고 R2 backups/db/에도 올린다.
# 사용: backend/scripts/backup_db.sh [저장 폴더]   (기본 ~/Backups/cutpick-db, 로컬은 최근 KEEP개만 남김)
# R2 업로드는 운영 백엔드 컨테이너(cutpick-backend-1) 안에서 그 R2 값과 클라이언트로 한다. 컨테이너가 없으면 실패로 끝난다
# 매일 실행: backend/deploy/cutpick-db-backup.timer(systemd). 끝에 보관 기간이 지난 기록(방문 로그 90일, 만료된 로그인 세션, 관리자 열람 기록 2년)을 지운다
# 되살리기: backend/scripts/restore_db.sh <파일 | r2:backups/db/<이름>> (기본은 임시 컨테이너 확인, 운영은 --into-prod)
set -euo pipefail
umask 077  # 덤프(사용자 개인정보)는 이 계정만 읽게 만든다

DIR="${1:-$HOME/Backups/cutpick-db}"
KEEP="${KEEP:-14}"
CONTAINER="${CONTAINER:-cutpick-postgres-1}"
DOCKER="${DOCKER:-docker}"
BACKEND="${BACKEND:-cutpick-backend-1}"

mkdir -p "$DIR"
out="$DIR/app-$(date +%Y%m%d-%H%M%S).dump"
tmp="$out.part"
trap 'rm -f "$tmp"' EXIT

"$DOCKER" exec "$CONTAINER" pg_dump -U app -d app -Fc > "$tmp"
# 덤프가 온전한지 목차를 읽어 확인한다(깨졌으면 여기서 멈추고 이전 백업은 지우지 않는다)
"$DOCKER" exec -i "$CONTAINER" pg_restore -l < "$tmp" | grep -q "TABLE DATA public editing_projects"
mv "$tmp" "$out"
echo "백업: $out ($(du -h "$out" | cut -f1))"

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

# 오래된 백업 정리: 이름순(=시간순)으로 최근 KEEP개만 남긴다
dumps=("$DIR"/app-*.dump)  # glob은 이름순으로 펼쳐진다
for ((i = 0; i < ${#dumps[@]} - KEEP; i++)); do
  rm -f "${dumps[$i]}"
  echo "지움: ${dumps[$i]}"
done

# 보관 기간이 지난 기록을 지운다(백업 뒤라 지운 행도 오늘 덤프에 남아 있다). R2 업로드와 같은 백엔드 컨테이너에서.
# 한 종류가 실패해도 나머지는 지우고, 실패가 있으면 0이 아닌 값으로 끝난다
"$DOCKER" exec "$BACKEND" python -m scripts.prune_expired_records
