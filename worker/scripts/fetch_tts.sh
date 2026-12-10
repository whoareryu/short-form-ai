#!/usr/bin/env bash
# 사진 홍보 영상 AI 음성 모델(Supertonic 3, Open RAIL-M)을 worker/assets/models/supertonic/에 받고 sha256을 확인한다.
# 출처 huggingface.co/supertone-oss-archive/supertonic-3, 라이선스는 worker/tts/MODEL_LICENSE.txt. 파일은 git이 무시한다. 받기는 사용자 승인 뒤에 실행한다.
set -euo pipefail
DIR="$(dirname "$0")/../assets/models/supertonic"
mkdir -p "$DIR/onnx" "$DIR/voice_styles"
cd "$DIR"

BASE=https://huggingface.co/supertone-oss-archive/supertonic-3/resolve/main
# 경로  sha256
FILES="
onnx/duration_predictor.onnx c3eb91414d5ff8a7a239b7fe9e34e7e2bf8a8140d8375ffb14718b1c639325db
onnx/text_encoder.onnx c7befd5ea8c3119769e8a6c1486c4edc6a3bc8365c67621c881bbb774b9902ff
onnx/tts.json 42078d3aef1cd43ab43021f3c54f47d2d75ceb4e75f627f118890128b06a0d09
onnx/unicode_indexer.json 9bf7346e43883a81f8645c81224f786d43c5b57f3641f6e7671a7d6c493cb24f
onnx/vector_estimator.onnx 883ac868ea0275ef0e991524dc64f16b3c0376efd7c320af6b53f5b780d7c61c
onnx/vocoder.onnx 085de76dd8e8d5836d6ca66826601f615939218f90e519f70ee8a36ed2a4c4ba
voice_styles/F1.json bbdec6ee00231c2c742ad05483df5334cab3b52fda3ba38e6a07059c4563dbc2
"

echo "$FILES" | while read -r name sha; do
  [ -n "$name" ] || continue
  if [ -f "$name" ]; then
    got=$(shasum -a 256 "$name" | cut -d' ' -f1)
    if [ "$got" != "$sha" ]; then
      rm -f "$name"
      echo "sha256 불일치, 파일을 지웠다(다시 실행하면 새로 받는다): $name ($got)" >&2
      exit 1
    fi
  else
    # 검증이 끝난 파일만 최종 이름으로 둔다
    curl -sSfL -o "$name.part" "$BASE/$name"
    got=$(shasum -a 256 "$name.part" | cut -d' ' -f1)
    if [ "$got" != "$sha" ]; then
      rm -f "$name.part"
      echo "sha256 불일치, 받은 파일을 지웠다: $name ($got)" >&2
      exit 1
    fi
    mv "$name.part" "$name"
  fi
  echo "확인: $name"
done
