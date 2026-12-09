#!/usr/bin/env bash
# 얼굴 찾기(YuNet)·같은 사람 판정(SFace) 모델을 opencv_zoo에서 받아 worker/assets/models/에 둔다(git 무시).
# 설계: docs/design/worker-face-blur.md 2장. 설치는 사용자 승인됨(2026-12-10).
set -euo pipefail
cd "$(dirname "$0")/.."

DIR=assets/models
BASE=https://github.com/opencv/opencv_zoo/raw/main/models
mkdir -p "$DIR"

# 고정 sha256 (2026-12-10 처음 받은 파일 기준). 다르면 멈춘다.
YUNET_SHA256="8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
SFACE_SHA256="0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79"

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
