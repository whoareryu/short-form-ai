#!/usr/bin/env bash
# 제품 배경 제거 모델 BiRefNet(ONNX, 224MB)을 studio/data/models/로 받고 sha256을 확인한다(git 무시).
# 출처: github.com/ZhengPeng7/BiRefNet 릴리스 v1(저장소가 올린 ONNX 변환본), 라이선스 MIT(docs/design/third-party-assets.md).
# 변형 장면(studio/gen/scene.py)과 게시 전 검사 variant_check가 studio/gen/matte.py로 쓴다. 없으면 변형이 모두 검사에서 떨어진다.
set -euo pipefail
cd "$(dirname "$0")/.."

DIR=data/models
NAME=BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx
URL=https://github.com/ZhengPeng7/BiRefNet/releases/download/v1/$NAME
SHA=5600024376f572a557870a5eb0afb1e5961636bef4e1e22132025467d0f03333  # studio/gen/matte.py BIREFNET_SHA256과 같다

sha256() {
  if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi
}

mkdir -p "$DIR"
dest="$DIR/$NAME"
if [ -f "$dest" ]; then
  got=$(sha256 "$dest")
  if [ "$got" != "$SHA" ]; then
    rm -f "$dest"
    echo "sha256 불일치, 파일을 지웠다(다시 실행하면 새로 받는다): $NAME ($got)" >&2
    exit 1
  fi
else
  # 한 번에 15분, 다시 받기까지 모두 18분 안(deploy.sh는 20분에 끊는다). 1분 넘게 초당 50KB보다 느리면 끊는다
  curl -sSfL --connect-timeout 10 --max-time 900 --speed-limit 51200 --speed-time 60 --retry 3 --retry-max-time 1080 \
    -o "$dest.part" "$URL"
  got=$(sha256 "$dest.part")
  if [ "$got" != "$SHA" ]; then
    rm -f "$dest.part"
    echo "sha256 불일치, 받은 파일을 지웠다: $NAME ($got)" >&2
    exit 1
  fi
  mv "$dest.part" "$dest"
fi
echo "확인: $NAME"
