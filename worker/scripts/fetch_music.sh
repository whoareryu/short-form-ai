#!/usr/bin/env bash
# 사진 홍보 영상 배경음악(CC0, Free Music Archive)을 worker/assets/music/에 받고 sha256을 확인한다.
# 곡 목록·출처·라이선스는 worker/assets/music/LICENSES.txt. 곡 파일은 git이 무시한다. 받기는 사용자 승인 뒤에 실행한다.
set -euo pipefail
cd "$(dirname "$0")/../assets/music"

BASE=https://files.freemusicarchive.org/storage-freemusicarchive-org/tracks
# 파일 이름  원본 파일  sha256
TRACKS="
doodles.mp3 rQGj86J7JXRwu3BRKtB6GIfnwCwI5slkTwfTWqvI.mp3 84db72387b14fa51294ba76a0bb3f72f39172527e5eb7964da8567596561ae72
projector-screen.mp3 SrYI6LJrSooBuV1Vz7XocwyKdkoXRFyNpgzn0lI4.mp3 b757435f375fc9290483e6ffabf763598664b1bb37fcd4644712529ba3dd5e04
pop-city.mp3 rHag2n5asnsKq7wtlIIgmthyjjgRytATpuRAxLia.mp3 56f23e70d986b5f2b2757d9a45c77de73e6b64250c74c2b5e6cd39462c31b2e4
"

echo "$TRACKS" | while read -r name file sha; do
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
    curl -sSfL -o "$name.part" "$BASE/$file"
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
