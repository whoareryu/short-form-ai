#!/usr/bin/env bash
# 릴스 효과음(CC0, OpenGameArt)을 worker/assets/sfx/에 받고 sha256을 확인한다.
# 목록·출처·라이선스는 worker/assets/sfx/LICENSES.txt. 소리 파일은 git이 무시한다.
set -euo pipefail
cd "$(dirname "$0")/../assets/sfx"

BASE=https://opengameart.org/sites/default/files
# 저장 이름  원본 파일  sha256
FILES="
whoosh.wav whoosh2_0.wav d3fbff5bb78b289af16b2dfa29083f07ef83b0cbaff4514c48dfda16d082b468
pop.wav pop_.wav a8723f07545e892679939b74c69be02e118e0ac73eddb7c5efffaa509abb7a20
ding.wav pleasing-bell.wav 3c851939ccf9146e49c1be0272386fdca1b1442bb034a5e6dcdfb3e0e144a411
"

echo "$FILES" | while read -r name file sha; do
  [ -n "$name" ] || continue
  if [ ! -f "$name" ]; then
    curl -sSfL -o "$name.part" "$BASE/$file"
    got=$(shasum -a 256 "$name.part" | cut -d' ' -f1)
    if [ "$got" != "$sha" ]; then
      rm -f "$name.part"
      echo "sha256 불일치, 받은 파일을 지웠다: $name ($got)" >&2
      exit 1
    fi
    mv "$name.part" "$name"
  fi
  got=$(shasum -a 256 "$name" | cut -d' ' -f1)
  if [ "$got" != "$sha" ]; then
    echo "sha256 불일치: $name ($got)" >&2
    exit 1
  fi
  echo "확인: $name"
done
