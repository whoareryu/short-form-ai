#!/usr/bin/env bash
# 주 1회 복원 검사: 가장 최근 암호화 백업(app-*.dump.age)을 임시 Postgres 컨테이너(운영 compose와 같은 이미지 digest)에
# 되살려 주요 표의 행 수를 확인하고 컨테이너를 지운다(restore_db.sh 기본 동작). 운영 DB는 건드리지 않는다.
# 사용: backend/scripts/restore_check.sh [백업 폴더]   (기본 ~/Backups/cutpick-db)
# 개인키: AGE_IDENTITY_FILE(환경 변수, 없으면 backend/.env의 같은 줄). 비었거나 파일이 없으면 검사를 건너뛰고 알린다(0으로 끝남).
#   개인키를 PC 밖에만 두면 자동 검사는 늘 건너뛴다. 그때는 사람이 키를 잠깐 가져와 손으로 돌린다.
# 평문 백업(.dump)은 검사하지 않는다. 암호화 백업이 없거나 되살리기·표 확인이 실패하면 1로 끝나 OnFailure가 알린다.
# 매주 실행: backend/deploy/cutpick-db-restore-check.timer
set -euo pipefail
umask 077

here="$(cd "$(dirname "$0")" && pwd)"
DIR="${1:-$HOME/Backups/cutpick-db}"
ENV_FILE="${ENV_FILE:-$here/../.env}"
NOTIFY="${NOTIFY:-$here/../../scripts/notify.sh}"
RESTORE="${RESTORE:-$here/restore_db.sh}"
# 있어야 하는 표. 행 수는 0이어도 되지만 alembic_version은 1줄이어야 한다
TABLES=(alembic_version identity_users editing_projects editing_jobs auth_sessions)

notify() { [ -x "$NOTIFY" ] && "$NOTIFY" "$1" "$2" || true; }

identity="${AGE_IDENTITY_FILE:-}"
if [ -z "$identity" ] && [ -f "$ENV_FILE" ]; then
  identity=$(sed -n 's/^AGE_IDENTITY_FILE=//p' "$ENV_FILE" | tail -n 1)
  identity="${identity%\"}"; identity="${identity#\"}"
fi
if [ -z "$identity" ] || [ ! -r "$identity" ]; then
  msg="AGE_IDENTITY_FILE가 없거나 읽을 수 없어 주간 복원 검사를 건너뛰었다(개인키를 PC 밖에 두면 손으로 돌린다: AGE_IDENTITY_FILE=<키> backend/scripts/restore_check.sh)"
  echo "$msg"
  notify "CutPick 복원 검사 건너뜀" "$msg"
  exit 0
fi

latest=$(find "$DIR" -maxdepth 1 -name 'app-*.dump.age' -printf '%f\n' 2> /dev/null | sort | tail -n 1)
[ -n "$latest" ] || { echo "암호화 백업(app-*.dump.age)이 $DIR 에 없다" >&2; exit 1; }
echo "검사할 백업: $DIR/$latest"

out=$(AGE_IDENTITY_FILE="$identity" "$RESTORE" "$DIR/$latest")
echo "$out"
for t in "${TABLES[@]}"; do
  n=$(awk -v t="$t" '$1 == t { print $2 }' <<< "$out")
  [[ "$n" =~ ^[0-9]+$ ]] || { echo "되살린 DB에 표 $t 가 없다" >&2; exit 1; }
done
[ "$(awk '$1 == "alembic_version" { print $2 }' <<< "$out")" = 1 ] || { echo "alembic_version이 1줄이 아니다" >&2; exit 1; }
echo "복원 검사 통과: $latest"
