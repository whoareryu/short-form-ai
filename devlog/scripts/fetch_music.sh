#!/usr/bin/env bash
# 개발 일지 배경음악(CC0, Free Music Archive)을 devlog/music/에 받고 sha256을 확인한다.
# 곡 목록·출처·라이선스는 devlog/music/LICENSES.txt. 곡 파일은 git이 무시한다.
set -euo pipefail
cd "$(dirname "$0")/../music"

BASE=https://files.freemusicarchive.org/storage-freemusicarchive-org/tracks
# 파일 이름  원본 파일  sha256
TRACKS="
doodles.mp3 rQGj86J7JXRwu3BRKtB6GIfnwCwI5slkTwfTWqvI.mp3 84db72387b14fa51294ba76a0bb3f72f39172527e5eb7964da8567596561ae72
projector-screen.mp3 SrYI6LJrSooBuV1Vz7XocwyKdkoXRFyNpgzn0lI4.mp3 b757435f375fc9290483e6ffabf763598664b1bb37fcd4644712529ba3dd5e04
bubbles.mp3 zh5usndkyEfVvKOz8dvsrCd1Ga0jfz4xIcLUendD.mp3 73efb557d8cfcca0f5cf3b435d3a0157bf9a702115b55266b8a2529f3997b542
pop-city.mp3 rHag2n5asnsKq7wtlIIgmthyjjgRytATpuRAxLia.mp3 56f23e70d986b5f2b2757d9a45c77de73e6b64250c74c2b5e6cd39462c31b2e4
"

echo "$TRACKS" | while read -r name file sha; do
  [ -n "$name" ] || continue
  if [ ! -f "$name" ]; then
    curl -sSfL -o "$name.part" "$BASE/$file"
    mv "$name.part" "$name"
  fi
  got=$(shasum -a 256 "$name" | cut -d' ' -f1)
  if [ "$got" != "$sha" ]; then
    echo "sha256 불일치: $name ($got)" >&2
    exit 1
  fi
  echo "확인: $name"
done
