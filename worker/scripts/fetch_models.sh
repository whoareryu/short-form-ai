#!/usr/bin/env bash
# 얼굴 찾기(YuNet)·같은 사람 판정(SFace) 모델을 opencv_zoo에서 받아 worker/assets/models/에 둔다(git 무시).
# 설계: docs/design/worker-face-blur.md 2장. 사용자 설치 승인 뒤에만 실행한다.
set -euo pipefail
cd "$(dirname "$0")/.."

DIR=assets/models
BASE=https://github.com/opencv/opencv_zoo/raw/main/models
mkdir -p "$DIR"

# 고정 sha256: 설치 승인 뒤 채움(처음 받은 파일의 해시를 확인해 적는다). 비어 있으면 확인 없이 해시만 출력한다.
YUNET_SHA256=""
SFACE_SHA256=""

fetch() {
  local url=$1 name=$2 want=$3
  curl -fL --retry 3 -o "$DIR/$name.part" "$url"
  local got
  got=$(shasum -a 256 "$DIR/$name.part" | cut -d' ' -f1)
  echo "$name sha256=$got"
  if [[ -n "$want" && "$got" != "$want" ]]; then
    rm -f "$DIR/$name.part"
    echo "해시가 다르다: $name (기대 $want)" >&2
    exit 1
  fi
  mv "$DIR/$name.part" "$DIR/$name"
}

fetch "$BASE/face_detection_yunet/face_detection_yunet_2023mar.onnx" face_detection_yunet_2023mar.onnx "$YUNET_SHA256"
fetch "$BASE/face_recognition_sface/face_recognition_sface_2021dec.onnx" face_recognition_sface_2021dec.onnx "$SFACE_SHA256"
