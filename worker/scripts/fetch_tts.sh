#!/usr/bin/env bash
# 사진 홍보 영상 AI 음성 모델(Supertonic 3, Open RAIL-M)을 worker/assets/models/supertonic/에 받고 sha256을 확인한다.
# 출처 huggingface.co/supertone-oss-archive/supertonic-3, 라이선스는 worker/tts/MODEL_LICENSE.txt. 파일은 git이 무시한다. scripts/deploy.sh가 릴스 목소리(M1)나 모델 파일이 없을 때만 부른다(실패하면 경고만, 배포는 계속).
set -euo pipefail
sha() {  # shasum이 없는 리눅스에서는 sha256sum
  if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi
}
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
voice_styles/F2.json 7c722c6a72707b1a77f035d67f0d1351ba187738e06f7683e8c72b1df3477fc6
voice_styles/F3.json 12f6ef2573baa2defa1128069cb59f203e3ab67c92af77b42df8a0e3a2f7c6ab
voice_styles/F4.json c2fa764c1225a76dfc3e2c73e8aa4f70d9ee48793860eb34c295fff01c2e032b
voice_styles/F5.json 45966e73316415626cf41a7d1c6f3b4c70dbc1ba2bee5c1978ef0ce33244fc8d
voice_styles/M1.json e35604687f5d23694b8e91593a93eec0e4eca6c0b02bb8ed69139ab2ea6b0a5b
voice_styles/M2.json b76cbf62bac707c710cf0ae5aba5e31eea1a6339a9734bfae33ab98499534a50
voice_styles/M3.json ea1ac35ccb91b0d7ecad533a2fbd0eec10c91513d8951e3b25fbba99954e159b
voice_styles/M4.json ca8eefad4fcd989c9379032ff3e50738adc547eeb5e221b82593a6d7b3bac303
voice_styles/M5.json dd22b92740314321f8ae11c5e87f8dd60d060f15dd3a632b5adf77f471f77af2
"

echo "$FILES" | while read -r name sha; do
  [ -n "$name" ] || continue
  if [ -f "$name" ]; then
    got=$(sha "$name")
    if [ "$got" != "$sha" ]; then
      rm -f "$name"
      echo "sha256 불일치, 파일을 지웠다(다시 실행하면 새로 받는다): $name ($got)" >&2
      exit 1
    fi
  else
    # 검증이 끝난 파일만 최종 이름으로 둔다
    curl -sSfL --connect-timeout 10 --speed-limit 10000 --speed-time 60 --max-time 1800 --retry 3 -o "$name.part" "$BASE/$name"
    got=$(sha "$name.part")
    if [ "$got" != "$sha" ]; then
      rm -f "$name.part"
      echo "sha256 불일치, 받은 파일을 지웠다: $name ($got)" >&2
      exit 1
    fi
    mv "$name.part" "$name"
  fi
  echo "확인: $name"
done
