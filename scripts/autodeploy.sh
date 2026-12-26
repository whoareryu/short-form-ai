#!/usr/bin/env bash
# 자동 배포: origin/main이 운영 폴더보다 앞서고 그 커밋의 CI가 성공했으면 scripts/deploy.sh를 돌린다.
# 백엔드 이미지 갱신(그 커밋의 :<SHA> 이미지로 backend 다시 만들기)도 deploy.sh가 한다(Watchtower는 2026-12-21에 뺐다).
# cutpick-autodeploy.timer가 5분마다 부른다(scripts/deploy/). 손으로: sudo systemctl start cutpick-autodeploy
# - CI가 아직이거나 실패한 커밋은 건너뛴다(조용히 0으로 끝난다. CI 실패는 GitHub에서 보인다).
# - deploy.sh가 실패하면 그 커밋을 기록하고 1로 끝나 알림이 한 번 간다. 같은 커밋은 다시 시도하지 않고 다음 커밋을 기다린다.
#   다시 시도하려면 ~/.local/state/cutpick-autodeploy-failed를 지운다.
# - deploy.sh가 75(CI·이미지가 아직)로 끝나면 실패로 적지 않고 0으로 끝나 다음 주기에 다시 본다.
# - 운영 폴더가 이미 최신이어도 backend 컨테이너의 revision 라벨이 그 커밋이 아니면(BACKEND_TAG 고정이 아닐 때) deploy.sh를 다시 돌린다
#   (병합 뒤 단계가 실패한 경우). 이때는 실패 기록이 있어도 돌리고, 같은 커밋으로 다시 실패하면 알림 없이 0으로 끝난다.
set -euo pipefail
cd "$(dirname "$0")/.."
DEPLOY="${DEPLOY:-scripts/deploy.sh}"

# 잠금 파일은 남이 미리 만들거나 바꿔치기할 수 있는 /tmp가 아니라 이 계정 폴더에 둔다(서비스와 손 실행이 같은 파일을 쓰도록 한 곳에 고정)
lockdir="$HOME/.local/state"
mkdir -p "$lockdir"
exec 9> "$lockdir/cutpick-autodeploy.lock"
flock -n 9 || { echo "이미 배포 중이다"; exit 0; }

git fetch -q origin main
sha=$(git rev-parse origin/main)
failed=~/.local/state/cutpick-autodeploy-failed
was_failed=0
[ -f "$failed" ] && [ "$(cat "$failed")" = "$sha" ] && was_failed=1

retry=0
if [ "$(git rev-parse HEAD)" = "$sha" ]; then
  # 운영 폴더는 최신이다. backend가 떠 있고 latest를 따르는데 다른 커밋 이미지면 다시 배포한다
  compose=(docker compose -f backend/docker-compose.prod.yml)
  id=$("${compose[@]}" ps -q backend 2> /dev/null || true)
  [ -n "$id" ] || exit 0
  image=$("${compose[@]}" config --images 2> /dev/null | grep short-form-ai-backend || true)
  [ "${image##*:}" = latest ] || exit 0
  rev=$(docker inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$id" 2> /dev/null || true)
  [ "$rev" = "$sha" ] && exit 0
  echo "운영 폴더는 ${sha:0:7}인데 backend는 ${rev:0:7}이다. 다시 배포한다"
  retry=1
elif [ "$was_failed" = 1 ]; then
  echo "${sha:0:7}는 배포에 실패했던 커밋이다. 다음 커밋을 기다린다"; exit 0
fi

ci=$(gh run list --commit "$sha" --workflow CI --event push --limit 1 --json status,conclusion --jq '.[0] | "\(.status)/\(.conclusion)"')
[ "$ci" = completed/success ] || { echo "${sha:0:7}: CI $ci, 건너뛴다"; exit 0; }

echo "${sha:0:7} 배포 시작"
code=0
"$DEPLOY" --wait 20 || code=$?
case "$code" in
  0) rm -f "$failed" ;;
  75) echo "${sha:0:7}: CI·이미지가 아직이다. 다음 주기에 다시 본다" ;;
  *)
    if [ "$retry" = 1 ] && [ "$was_failed" = 1 ]; then
      echo "${sha:0:7} 다시 배포도 실패(이미 알렸다). 다음 주기에 다시 본다"; exit 0
    fi
    mkdir -p "$(dirname "$failed")" && echo "$sha" > "$failed"
    echo "${sha:0:7} 배포 실패"; exit 1 ;;
esac
