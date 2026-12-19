#!/usr/bin/env bash
# AI 음성 엔진 Qwen3-TTS 1.7B CustomVoice(Apache-2.0, 화자 Sohee)를 설치한다. 사용자 결정 2026-12-19.
# 1) 전용 venv worker/tts/qwen3/.venv(torch cu128 + qwen-tts, 약 7GB, 작업자 venv와 섞지 않는다)
# 2) 모델 worker/assets/models/qwen3-tts/(약 4.3GB, 커밋 고정, sha256 확인, git 무시)
# 출처 huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice. scripts/deploy.sh가 venv나 모델이 없을 때만 부른다(실패하면 경고만).
# uv가 필요하다. 같은 PC의 uv 캐시에 torch가 있으면(devlog/imagegen) 다시 받지 않는다.
set -euo pipefail
sha() {
  if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi
}
WORKER="$(cd "$(dirname "$0")/.." && pwd)"

VENV="$WORKER/tts/qwen3/.venv"
if ! "$VENV/bin/python" -c "import qwen_tts, torch" 2>/dev/null; then
  (cd "$WORKER/tts/qwen3" &&
    uv venv -q --allow-existing .venv --python 3.12 &&
    uv pip install -q --python .venv/bin/python --index-url https://download.pytorch.org/whl/cu128 torch==2.11.0 torchaudio==2.11.0 &&
    uv pip install -q --python .venv/bin/python -r requirements.txt)
  echo "확인: 음성 venv $VENV"
fi

DIR="$WORKER/assets/models/qwen3-tts"
mkdir -p "$DIR/speech_tokenizer"
cd "$DIR"
BASE=https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice/resolve/0c0e3051f131929182e2c023b9537f8b1c68adfe
# 경로  sha256
FILES="
config.json 17a07f527a1c25ea30b4e023a184482a23d3e279d697b1dc81b1bde498d29cf9
generation_config.json f1b90b4513f3b34c62851049e2492d7b4c5940daf1276f89c82b8ef04127f3aa
merges.txt 599bab54075088774b1733fde865d5bd747cbcc7a547c5bc12610e874e26f5e3
model.safetensors 38b1d5971bdbd982b561cccec982669a53b0537c3cf5e9bd4778ed07bb2f5137
preprocessor_config.json efdde1022ea9d76928bf7a9cd53139138f5ba2e466e837f08f6105ab1af1c119
speech_tokenizer/config.json ee65bb901c876664ab8707c487157aa1a6ee57c65969b28fb5ec9dc211e68167
speech_tokenizer/configuration.json 6bc26d64eb5024b4d1dab5a52371958b429256d6c9d59787f1f5294a54e0cebd
speech_tokenizer/model.safetensors 836b7b357f5ea43e889936a3709af68dfe3751881acefe4ecf0dbd30ba571258
speech_tokenizer/preprocessor_config.json fcb3805e597e786d4067706e602f6688524640f8d3396790e2e09b5942fcbdfb
tokenizer_config.json dc3c31c3bdaedd5016382bb3cbe07323026775ad51f5a4fb564505992ae4a670
vocab.json ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910
"

echo "$FILES" | while read -r name sum; do
  [ -n "$name" ] || continue
  if [ -f "$name" ]; then
    got=$(sha "$name")
    if [ "$got" != "$sum" ]; then
      rm -f "$name"
      echo "sha256 불일치, 파일을 지웠다(다시 실행하면 새로 받는다): $name ($got)" >&2
      exit 1
    fi
  else
    curl -sSfL --connect-timeout 10 --speed-limit 10000 --speed-time 60 --max-time 3600 --retry 3 -o "$name.part" "$BASE/$name"
    got=$(sha "$name.part")
    if [ "$got" != "$sum" ]; then
      rm -f "$name.part"
      echo "sha256 불일치, 받은 파일을 지웠다: $name ($got)" >&2
      exit 1
    fi
    mv "$name.part" "$name"
  fi
  echo "확인: $name"
done
