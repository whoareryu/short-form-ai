#!/usr/bin/env bash
# 얼굴 찾기(YuNet)·같은 사람 판정(SFace) 모델을 opencv_zoo에서 받아 worker/assets/models/에 둔다(git 무시).
# 설계: docs/design/worker-face-blur.md 2장. 설치는 사용자 승인됨(2026-12-10).
# GPU 검출용 가변 입력 사본도 만든다(docs/design/worker-gpu-face-detect.md, 승인 2026-12-14). uv가 없으면 건너뛴다.
# 번호판 찾기용 차량(YOLOX)·번호판(RT-DETRv2 R18) 모델도 받는다(docs/design/worker-plate-blur.md, 승인 2026-12-17).
set -euo pipefail
cd "$(dirname "$0")/.."

DIR=assets/models
BASE=https://github.com/opencv/opencv_zoo/raw/main/models
mkdir -p "$DIR"

# 고정 sha256 (2026-12-10 처음 받은 파일 기준). 다르면 멈춘다.
YUNET_SHA256="8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
SFACE_SHA256="0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79"
YOLOX_SHA256="c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063"
PLATE_SHA256="50f9bf9d7eaa97ade59063ba608107203d0575a84c0fb27e0ebf3bab6f594366"
PLATE_URL=https://huggingface.co/Topurrra/rtdetr-license-plate-detection-onnx/resolve/aecb24a78e31cea03f59b83156d55dde84f20d94/plate_rtdetr.onnx
YUNET_DYN_SHA256="2ef91cc32975bd4a7090432b96efab2f9e15f3b98c74faf835c1b7236bdfd972"  # onnx 1.20.1로 만든 사본(uint8 RGB 입력)

# $DIR/$name.part의 해시가 맞으면 $name으로 옮기고, 다르면 지우고 멈춘다.
keep() {
  local name=$1 want=$2 got
  got=$(shasum -a 256 "$DIR/$name.part" | cut -d' ' -f1)
  echo "$name sha256=$got"
  if [[ -n "$want" && "$got" != "$want" ]]; then
    rm -f "$DIR/$name.part"
    echo "해시가 다르다: $name (기대 $want)" >&2
    exit 1
  fi
  mv "$DIR/$name.part" "$DIR/$name"
}

fetch() {
  curl -fL --retry 3 --connect-timeout 10 --max-time 600 -o "$DIR/$2.part" "$1"
  keep "$2" "$3"
}

fetch "$BASE/face_detection_yunet/face_detection_yunet_2023mar.onnx" face_detection_yunet_2023mar.onnx "$YUNET_SHA256"
fetch "$BASE/face_recognition_sface/face_recognition_sface_2021dec.onnx" face_recognition_sface_2021dec.onnx "$SFACE_SHA256"
fetch "$BASE/object_detection_yolox/object_detection_yolox_2022nov.onnx" object_detection_yolox_2022nov.onnx "$YOLOX_SHA256"
fetch "$PLATE_URL" license_plate_rtdetr_v2_r18vd.onnx "$PLATE_SHA256"

if command -v uv >/dev/null; then
  uv run -q --no-project --with onnx==1.20.1 python scripts/yunet_dynamic.py \
    "$DIR/face_detection_yunet_2023mar.onnx" "$DIR/face_detection_yunet_2023mar_dyn.onnx.part"
  keep face_detection_yunet_2023mar_dyn.onnx "$YUNET_DYN_SHA256"
else
  echo "uv가 없어 GPU 검출용 사본을 만들지 않는다(cv2 검출만 쓴다)" >&2
fi
