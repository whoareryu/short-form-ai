#!/usr/bin/env bash
# 매일 설명 릴스 한 편. 사용자 타이머 cutpick-explainer-daily.timer가 매일 06:00(한국)에 부른다.
# 운영 폴더(~/srv/short-form, scripts/deploy.sh로만 갱신)에서 devlog.explainer.daily를 돌린다. 인스타에 올리지 않는다.
# 결과는 기본 /mnt/c/Users/user/Downloads/cutpick-samples/daily/<날짜>/, 끝나면 슬랙 DM으로 한두 줄 알린다.
set -euo pipefail
DIR="${CUTPICK_EXPLAINER_DIR:-$HOME/srv/short-form}"
cd "$DIR"
exec worker/.venv/bin/python -m devlog.explainer.daily "$@"
