#!/usr/bin/env bash
# 운영 폴더(~/srv/short-form)를 main 최신으로 올리고, 작업자 의존성을 맞춘 뒤, 이미 떠 있는 서비스만 다시 띄운다.
# 사용: ~/srv/short-form/scripts/deploy.sh
# 떠 있지 않은 것은 켜지 않는다: compose 묶음은 떠 있을 때만 pull·up, 작업자는 try-restart.
# 그래서 맥에서 넘어오기 전에 돌려도 이 PC에 터널이 생기지 않는다(같은 터널에 둘이 붙으면 요청이 두 DB로 갈라진다).
# 작업자 재시작은 처리 중인 작업이 끝날 때까지(최대 30분) 기다린다. sudo 비밀번호를 묻는다.
set -euo pipefail
cd "$(dirname "$0")/.."

[ "$(git branch --show-current)" = main ] || { echo "main 브랜치가 아니다"; exit 1; }
[ -z "$(git status --porcelain)" ] || { echo "바뀐 파일이 있다. 정리한 뒤 다시 실행한다"; git status --short; exit 1; }
git pull --ff-only

(cd worker && uv pip install -q --python .venv/bin/python -r requirements-gpu.txt --excludes excludes-gpu.txt)

compose=(docker compose -f backend/docker-compose.prod.yml)
if [ -n "$("${compose[@]}" ps -q)" ]; then
  mkdir -p ~/Backups/cutpick-db/pre-migrate  # 백엔드 마이그레이션 직전 덤프. docker가 만들면 root 소유가 된다
  "${compose[@]}" pull -q
  # compose의 시작 명령(scripts/start.sh)이 받은 이미지에 없으면 멈춘다: main 머지 직후 CI가 새 이미지를 올리기 전에
  # 돌리면 예전 이미지로 컨테이너를 다시 만들다 실패해 백엔드·터널이 내려간다(2026-12-14 사고)
  backend_image=$(sed -n 's/^ *image: *\(.*short-form-ai-backend.*\)$/\1/p' backend/docker-compose.prod.yml)
  docker run --rm --entrypoint sh "$backend_image" -c 'test -x scripts/start.sh' || {
    echo "받은 백엔드 이미지에 scripts/start.sh가 없다. CI가 새 이미지를 올린 뒤 다시 실행한다(지금 컨테이너는 그대로 둔다)"
    exit 1
  }
  "${compose[@]}" up -d
else
  echo "운영 묶음이 떠 있지 않아 건너뛴다"
fi

# 단위 파일이 설치본과 다르면 알린다(복사와 daemon-reload는 사람이 한다)
for f in worker/deploy/*.service devlog/deploy/*.service devlog/deploy/*.timer backend/deploy/*.service backend/deploy/*.timer scripts/deploy/*.service; do
  cmp -s "$f" "/etc/systemd/system/$(basename "$f")" || echo "확인: $f 가 /etc/systemd/system 설치본과 다르다"
done

# devlog가 작업자 venv를 쓰는 중이면 끝날 때까지 기다린 뒤 작업자를 다시 띄운다
while systemctl is-active -q cutpick-devlog-post cutpick-devlog-beforeafter cutpick-devlog-daily; do
  echo "devlog 실행 중, 기다린다"; sleep 10
done
sudo systemctl try-restart cutpick-worker

# 점검
if [ -n "$("${compose[@]}" ps -q backend)" ]; then
  code=000
  for _ in $(seq 30); do  # 시작할 때 마이그레이션을 적용하므로 잠깐 기다린다
    code=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/api/v1/auth/me || true)
    [ "$code" = 401 ] && break
    sleep 2
  done
  echo "백엔드 /api/v1/auth/me: $code (401이면 정상)"
fi
echo "작업자: $(systemctl is-active cutpick-worker || true)"
systemctl list-timers 'cutpick-*' --no-pager
