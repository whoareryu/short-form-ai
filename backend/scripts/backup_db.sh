#!/usr/bin/env bash
# 운영 Postgres(cutpick-postgres-1)를 pg_dump 사용자 지정 형식으로 떠서 맥 로컬 폴더에 둔다.
# 사용: backend/scripts/backup_db.sh [저장 폴더]   (기본 ~/Backups/cutpick-db, 최근 KEEP개만 남김)
# 매일 실행: backend/deploy/com.cutpick.db-backup.plist
# 되살리기: docker exec -i cutpick-postgres-1 pg_restore -U app -d app --clean --if-exists < <파일>
set -euo pipefail

DIR="${1:-$HOME/Backups/cutpick-db}"
KEEP="${KEEP:-14}"
CONTAINER="${CONTAINER:-cutpick-postgres-1}"
DOCKER="${DOCKER:-docker}"

mkdir -p "$DIR"
out="$DIR/app-$(date +%Y%m%d-%H%M%S).dump"
tmp="$out.part"
trap 'rm -f "$tmp"' EXIT

"$DOCKER" exec "$CONTAINER" pg_dump -U app -d app -Fc > "$tmp"
# 덤프가 온전한지 목차를 읽어 확인한다(깨졌으면 여기서 멈추고 이전 백업은 지우지 않는다)
"$DOCKER" exec -i "$CONTAINER" pg_restore -l < "$tmp" | grep -q "TABLE DATA public editing_projects"
mv "$tmp" "$out"
echo "백업: $out ($(du -h "$out" | cut -f1))"

# 오래된 백업 정리: 이름순(=시간순)으로 최근 KEEP개만 남긴다
dumps=("$DIR"/app-*.dump)  # glob은 이름순으로 펼쳐진다
for ((i = 0; i < ${#dumps[@]} - KEEP; i++)); do
  rm -f "${dumps[$i]}"
  echo "지움: ${dumps[$i]}"
done
