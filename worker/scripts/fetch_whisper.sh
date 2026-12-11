#!/usr/bin/env bash
# faster-whisper(CTranslate2) 받아쓰기 가중치를 worker/assets/models/faster-whisper/<모델>/에 받고 sha256을 확인한다.
# 출처 huggingface.co/Systran/faster-whisper-small, huggingface.co/dropbox-dash/faster-whisper-large-v3-turbo
# (옛 이름 mobiuslabsgmbh/…, 둘 다 MIT). 설계는 docs/design/worker-linux-gpu.md 5장. 파일은 git이 무시한다.
# 쓰기: fetch_whisper.sh [small] [large-v3-turbo]  (인자가 없으면 둘 다)
set -euo pipefail
DIR="$(dirname "$0")/../assets/models/faster-whisper"
WANT="${*:-small large-v3-turbo}"

sha256() {
  if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi
}

# 모델  저장소  파일  sha256
FILES="
small Systran/faster-whisper-small config.json b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828
small Systran/faster-whisper-small model.bin 3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671
small Systran/faster-whisper-small tokenizer.json fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab
small Systran/faster-whisper-small vocabulary.txt 34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913
large-v3-turbo dropbox-dash/faster-whisper-large-v3-turbo config.json b0253ea6c0d3bea6b1e19e91a02acfd3b53f4467362efcb5a3e6b16c9b3a9b7e
large-v3-turbo dropbox-dash/faster-whisper-large-v3-turbo model.bin e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da
large-v3-turbo dropbox-dash/faster-whisper-large-v3-turbo preprocessor_config.json 7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711
large-v3-turbo dropbox-dash/faster-whisper-large-v3-turbo tokenizer.json 297b13372ac43916285644fb9687add3cc62ee2a1adb60da3dc25cc94c1871fd
large-v3-turbo dropbox-dash/faster-whisper-large-v3-turbo vocabulary.json c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1
"

echo "$FILES" | while read -r model repo file sha; do
  [ -n "$model" ] || continue
  case " $WANT " in *" $model "*) ;; *) continue ;; esac
  mkdir -p "$DIR/$model"
  name="$DIR/$model/$file"
  if [ -f "$name" ]; then
    got=$(sha256 "$name")
    if [ "$got" != "$sha" ]; then
      rm -f "$name"
      echo "sha256 불일치, 파일을 지웠다(다시 실행하면 새로 받는다): $model/$file ($got)" >&2
      exit 1
    fi
  else
    # 검증이 끝난 파일만 최종 이름으로 둔다
    curl -sSfL -o "$name.part" "https://huggingface.co/$repo/resolve/main/$file"
    got=$(sha256 "$name.part")
    if [ "$got" != "$sha" ]; then
      rm -f "$name.part"
      echo "sha256 불일치, 받은 파일을 지웠다: $model/$file ($got)" >&2
      exit 1
    fi
    mv "$name.part" "$name"
  fi
  echo "확인: $model/$file"
done
