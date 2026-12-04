#!/usr/bin/env bash
# 이미 있는 개발 DB 볼륨에 조회 전용 역할 app_readonly를 적용한다(initdb는 새 볼륨에서만 돈다).
# 실행: backend/scripts/apply_readonly_role.sh  (컨테이너 shortform-postgres가 떠 있어야 한다)
set -euo pipefail
cd "$(dirname "$0")/.."
docker exec -i shortform-postgres psql -U app -d app -v ON_ERROR_STOP=1 < docker/initdb/02-create-readonly-role.sql
