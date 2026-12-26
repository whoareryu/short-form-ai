#!/usr/bin/env bash
# 운영 폴더(~/srv/short-form)를 main 최신으로 올리고, 작업자 의존성을 맞춘 뒤, 이미 떠 있는 서비스만 다시 띄운다.
# 사용: ~/srv/short-form/scripts/deploy.sh [--wait [분]]
# 무엇이든 바꾸기 전에 origin/main 최신 커밋의 CI가 성공했고 그 커밋의 백엔드 이미지(:<SHA>)가 GHCR에 있는지 본다.
# 아니면 아무것도 바꾸지 않고 끝난다: CI 실패는 1, CI·이미지가 아직이면 75(autodeploy.sh가 실패로 적지 않고 다음 주기에 다시 본다).
# --wait면 CI·이미지를 최대 N분(기본 30) 기다린다. gh(로그인)와 docker가 필요하다.
# 백엔드 이미지 갱신도 여기서만 한다(Watchtower 없음): 이 커밋의 :<SHA> 이미지를 받아 backend를 다시 만든다.
# 떠 있지 않은 것은 켜지 않는다: compose 묶음은 떠 있을 때만 pull·up, 작업자는 try-restart.
# 그래서 맥에서 넘어오기 전에 돌려도 이 PC에 터널이 생기지 않는다(같은 터널에 둘이 붙으면 요청이 두 DB로 갈라진다).
# 작업자 재시작은 처리 중인 작업이 끝날 때까지(최대 30분) 기다린다. sudo 비밀번호를 묻는다(자동 배포는 scripts/deploy/cutpick-autodeploy.sudoers로 묻지 않는다).
set -euo pipefail
cd "$(dirname "$0")/.."

[ "$(git branch --show-current)" = main ] || { echo "main 브랜치가 아니다"; exit 1; }
[ -z "$(git status --porcelain)" ] || { echo "바뀐 파일이 있다. 정리한 뒤 다시 실행한다"; git status --short; exit 1; }

wait_min=0
case "${1:-}" in
  "") ;;
  --wait) wait_min="${2:-30}"; [[ "$wait_min" =~ ^[0-9]+$ ]] || { echo "--wait 뒤에는 분(숫자)을 적는다"; exit 1; } ;;
  *) echo "사용: scripts/deploy.sh [--wait [분]]"; exit 1 ;;
esac

# 2026-12-14 사고: CI가 새 이미지를 올리기 전에 돌려 새 compose 명령이 예전 이미지로 떠 API가 내려갔다.
# 그래서 git pull 전에 받을 커밋의 CI와 이미지를 확인한다
command -v gh > /dev/null || { echo "gh가 없다. 설치하고 gh auth login 한 뒤 다시 실행한다(아무것도 바꾸지 않았다)"; exit 1; }
gh auth status > /dev/null 2>&1 || { echo "gh 로그인이 없다. gh auth login 한 뒤 다시 실행한다(아무것도 바꾸지 않았다)"; exit 1; }
image_repo=ghcr.io/whoareryu/short-form-ai-backend
git fetch -q origin main
sha=$(git rev-parse origin/main)
deadline=$(( $(date +%s) + wait_min * 60 ))
while :; do
  ci=$(gh run list --commit "$sha" --workflow CI --event push --limit 1 --json status,conclusion --jq '.[0] | "\(.status)/\(.conclusion)"' 2>&1) || {
    echo "CI 상태를 읽지 못했다: $ci (아무것도 바꾸지 않았다)"; exit 1; }
  case "$ci" in
    completed/success)
      if docker manifest inspect "$image_repo:$sha" > /dev/null 2>&1; then
        echo "확인: ${sha:0:7} CI 성공, 이미지 있음"; break
      fi
      why="이미지 $image_repo:${sha:0:7}가 아직 없다" ;;
    completed/*) echo "${sha:0:7}의 CI가 실패했다($ci). 고친 뒤 다시 실행한다(아무것도 바꾸지 않았다)"; exit 1 ;;
    null/null) why="CI 실행이 아직 없다" ;;
    *) why="CI가 아직이다($ci)" ;;
  esac
  if [ "$(date +%s)" -ge "$deadline" ]; then
    echo "${sha:0:7}: $why. CI·이미지가 아직이다, 아무것도 바꾸지 않았다(--wait로 기다릴 수 있다)"; exit 75
  fi
  echo "${sha:0:7}: $why, 30초 뒤 다시 본다"; sleep 30
done

# 백엔드 이미지 갱신(2026-12-21 Watchtower를 빼고 여기서만 한다). BACKEND_TAG(backend/.env)로 고정하지 않았으면 이 커밋의
# :<SHA> 이미지를 받아 라벨의 커밋을 확인한다. 받기·확인은 git을 바꾸기 전에 해서 실패하면 아무것도 바꾸지 않는다.
# latest를 직접 받지 않으므로 그 사이 main이 또 앞서도 이 커밋 이미지로 뜬다. 고정 중이면 그 태그를 그대로 쓴다(롤백)
compose=(docker compose -f backend/docker-compose.prod.yml)
stack_up=0
[ -n "$("${compose[@]}" ps -q)" ] && stack_up=1
if [ "$stack_up" = 1 ]; then
  backend_image=$("${compose[@]}" config --images | grep short-form-ai-backend)
  pinned=1
  if [ "${backend_image##*:}" = latest ]; then
    pinned=0
    docker pull -q "$image_repo:$sha" > /dev/null
    rev=$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$image_repo:$sha")
    [ "$rev" = "$sha" ] || { echo "받은 $image_repo:${sha:0:7}의 커밋($rev)이 ${sha:0:7}가 아니다(아무것도 바꾸지 않았다)"; exit 1; }
  fi
  "${compose[@]}" pull -q postgres cloudflared  # 태그@digest 고정이라 이미 있으면 받지 않는다. 실패하면 git을 바꾸기 전에 멈춘다
fi

git merge --ff-only -q "$sha"

# 오래 걸리는 받기보다 먼저 백엔드를 다시 띄워, 그것들이 실패해도 백엔드는 새것이 된다
if [ "$stack_up" = 1 ]; then
  mkdir -p ~/Backups/cutpick-db/pre-migrate  # 백엔드 마이그레이션 직전 덤프. docker가 만들면 root 소유가 된다
  if [ "$pinned" = 0 ]; then
    old_id=$(docker image inspect --format '{{.Id}}' "$backend_image" 2> /dev/null || true)
    docker tag "$image_repo:$sha" "$backend_image"
    docker rmi "$image_repo:$sha" > /dev/null  # 태그만 뗀다(이미지는 latest로 남는다). SHA 태그는 GHCR에 남아 롤백에 쓴다
  else
    echo "백엔드는 BACKEND_TAG로 고정 중: $backend_image"
    "${compose[@]}" pull -q backend
  fi
  "${compose[@]}" up -d
  # 예전 백엔드 이미지를 지운다(Watchtower --cleanup이 하던 일). 아직 쓰는 컨테이너가 있으면 지워지지 않고 넘어간다
  new_id=$(docker image inspect --format '{{.Id}}' "$backend_image")
  if [ -n "${old_id:-}" ] && [ "$old_id" != "$new_id" ]; then docker rmi "$old_id" > /dev/null 2>&1 || true; fi
else
  echo "운영 묶음이 떠 있지 않아 건너뛴다"
fi

(cd worker && uv pip install -q --python .venv/bin/python -r requirements-gpu.txt --excludes excludes-gpu.txt)
# 번호판 모델이 없을 때만 받는다. 실패해도 배포는 이어 가고 작업자는 번호판 없이 돈다(docs/design/worker-plate-blur.md)
m=worker/assets/models
[ -f $m/object_detection_yolox_2022nov.onnx ] && [ -f $m/license_plate_rtdetr_v2_r18vd.onnx ] ||
  worker/scripts/fetch_models.sh || echo "경고: 번호판 모델을 받지 못했다. 번호판은 가려지지 않는다"

# 릴스 글꼴(git 밖)은 없을 때만 받는다. 받지 못해도 배포는 계속한다(없으면 ExtraBold로 그린다)
if [ ! -f worker/assets/fonts/Pretendard-SemiBold.otf ] || [ ! -f worker/assets/fonts/JetBrainsMono-Medium.ttf ]; then
  worker/scripts/fetch_fonts.sh || echo "경고: 릴스 글꼴을 받지 못했다. ExtraBold로 그린다(worker/scripts/fetch_fonts.sh를 다시 실행한다)"
fi

# 릴스 목소리(M1)·효과음(git 밖)도 없을 때만 받는다. 받지 못해도 배포는 계속한다
# (목소리가 없으면 개발 일지는 효과음만, 가상 상품 릴스는 음성 없이 만들고 변형 배치는 시작하지 않는다. 효과음이 없으면 빼고 만든다)
tts=worker/assets/models/supertonic
if [ ! -f "$tts/voice_styles/M1.json" ] || [ ! -f "$tts/onnx/vocoder.onnx" ]; then
  worker/scripts/fetch_tts.sh || echo "경고: 릴스 목소리를 받지 못했다(worker/scripts/fetch_tts.sh를 다시 실행한다)"
fi
# AI 음성 엔진 Qwen3-TTS(Sohee, 전용 venv + 모델 4.3GB, 사용자 결정 2026-12-19)도 없을 때만 설치한다. 받지 못하면
# 경고를 남기고 위 Supertonic 목소리로 대신 만든다(tts.voice 대체, CUTPICK_TTS_ENGINE=supertonic이면 처음부터 예전 엔진)
if ! worker/tts/qwen3/.venv/bin/python -c "import qwen_tts" >/dev/null 2>&1 || [ ! -f worker/assets/models/qwen3-tts/model.safetensors ]; then
  timeout 2400 worker/scripts/fetch_qwen_tts.sh || echo "경고: Qwen 음성을 설치하지 못했다(worker/scripts/fetch_qwen_tts.sh를 다시 실행한다)"
fi
if [ ! -f worker/assets/sfx/whoosh.wav ] || [ ! -f worker/assets/sfx/pop.wav ] || [ ! -f worker/assets/sfx/ding.wav ]; then
  worker/scripts/fetch_sfx.sh || echo "경고: 릴스 효과음을 받지 못했다. 효과음 없이 만든다(worker/scripts/fetch_sfx.sh를 다시 실행한다)"
fi
# 서비스 배경음악(git 밖): 없는 곡만 받고 있는 곡은 sha256만 본다. 받지 못해도 배포는 계속한다(있는 곡만 돌려 쓴다)
worker/scripts/fetch_music.sh || echo "경고: 배경음악을 다 받지 못했다. 있는 곡만 쓴다(worker/scripts/fetch_music.sh를 다시 실행한다)"

# 여행일지 도시 표(GeoNames, git 밖)도 없을 때만 받는다. 받지 못해도 배포는 계속한다(없으면 여행일지에 장소를 쓰지 않는다)
if [ ! -f worker/assets/geo/cities.tsv ]; then
  timeout 1200 worker/scripts/fetch_geonames.sh || echo "경고: 도시 표를 받지 못했다. 여행일지에 장소 없이 만든다(worker/scripts/fetch_geonames.sh를 다시 실행한다)"
fi

# 변형 배경 제거 모델(BiRefNet 224MB, git 밖)도 없을 때만 받는다. 받지 못해도 배포는 계속한다(없으면 밤 변형이 게시 전 검사에서 떨어진다)
# 자동 배포 한도(90분) 안에서 작업자 재시작까지 가도록 20분에서 끊는다
if [ ! -f studio/data/models/BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx ]; then
  timeout 1200 studio/scripts/fetch_matte.sh || echo "경고: 배경 제거 모델을 받지 못했다. 변형이 검사에서 떨어진다(studio/scripts/fetch_matte.sh를 다시 실행한다)"
fi

# 게시 전 판정의 화면 글자 OCR 모델(RapidOCR, git 밖)을 미리 받는다. 이미 있으면 sha256만 보고 지나간다.
# 받지 못해도 배포는 계속한다(그때는 게시 전 판정이 OCR 오류로 올리지 않는다, docs/design/devlog-shorts.md 10절)
timeout 300 worker/.venv/bin/python -m devlog.ocrcheck ||
  echo "경고: OCR 모델을 받지 못했다. 게시 전 판정이 실패한다(worker/.venv/bin/python -m devlog.ocrcheck를 다시 실행한다)"

# 단위 파일이 설치본과 다르면 알린다(복사와 daemon-reload는 사람이 한다)
for f in worker/deploy/*.service devlog/deploy/*.service devlog/deploy/*.timer studio/deploy/*.service studio/deploy/*.timer backend/deploy/*.service backend/deploy/*.timer scripts/deploy/*.service scripts/deploy/*.timer; do
  cmp -s "$f" "/etc/systemd/system/$(basename "$f")" || echo "확인: $f 가 /etc/systemd/system 설치본과 다르다"
done

# devlog가 작업자 venv를 쓰는 중이면 끝날 때까지 기다린 뒤 작업자를 다시 띄운다
# 변형 배치(cutpick-studio-variants)는 기다리지 않는다: 6시간 넘게 돌아 자동 배포 시간 제한(90분)을 넘고, 작업자와 원래 함께 돈다(GPU 잠금으로 번갈아 씀)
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
