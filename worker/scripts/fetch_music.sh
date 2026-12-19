#!/usr/bin/env bash
# 서비스 영상 배경음악(CC0·CC BY, Free Music Archive)을 worker/assets/music/에 받고 sha256을 확인한다.
# 곡 목록·출처·라이선스는 worker/assets/music/LICENSES.txt. 곡 파일은 git이 무시한다. 받기는 사용자 승인 뒤에 실행한다.
set -euo pipefail
cd "$(dirname "$0")/../assets/music"

BASE=https://files.freemusicarchive.org/storage-freemusicarchive-org
# 파일 이름  원본 경로(BASE 아래)  sha256
TRACKS="
doodles.mp3 tracks/rQGj86J7JXRwu3BRKtB6GIfnwCwI5slkTwfTWqvI.mp3 84db72387b14fa51294ba76a0bb3f72f39172527e5eb7964da8567596561ae72
projector-screen.mp3 tracks/SrYI6LJrSooBuV1Vz7XocwyKdkoXRFyNpgzn0lI4.mp3 b757435f375fc9290483e6ffabf763598664b1bb37fcd4644712529ba3dd5e04
pop-city.mp3 tracks/rHag2n5asnsKq7wtlIIgmthyjjgRytATpuRAxLia.mp3 56f23e70d986b5f2b2757d9a45c77de73e6b64250c74c2b5e6cd39462c31b2e4
enthusiast.mp3 music/no_curator/Tours/Enthusiast/Tours_-_01_-_Enthusiast.mp3 e6bac545159bdfd357fceba0e59734d413747a88fd65b965750c625c5eb81637
disco-high.mp3 music/Oddio_Overplay/UltraCat/Disco_High/UltraCat_-_01_-_Disco_High.mp3 2ad8bf9c879dfc1efb560681ccf566cea3f584dc6b46ad4fe035bdd6e4919c95
day-bird.mp3 music/WFMU/Broke_For_Free/Directionless_EP/Broke_For_Free_-_03_-_Day_Bird.mp3 19f31d82775201ccc18ba4d946109afffb2a3849ce7fea07cf9fa5d8b9b74246
sluice.mp3 music/WFMU/Sawako/Summer_Tour_Remix_v1/Sawako_-_06_-_Sluice.mp3 92c2e74163044668e5c1ed872c3e937c610322511cee1ed6f60f2162f9966e73
acoustic-meditation.mp3 music/ccCommunity/Jason_Shaw/Audionautix_Acoustic/Jason_Shaw_-_ACOUSTIC_MEDITATION.mp3 cb21a14d12dc0adfc20b0fea0a175b340e06149f367dcaa47e09f2ce21adc3b6
go-to-the-picnic.mp3 music/no_curator/Loyalty_Freak_Music/POSITIVE_ATTITUDE_/Loyalty_Freak_Music_-_01_-_Go_to_the_Picnic.mp3 dbeaad7bb137f39f5d3e7ee5c83b2ac53f4963cc92f3d3fe6321c490e1760cf1
something-elated.mp3 music/WFMU/Broke_For_Free/Something_EP/Broke_For_Free_-_05_-_Something_Elated.mp3 644c07861766a0575af960990fff394c7343755ff285dfb594dc2ab0231e6589
someone-elses-memories.mp3 music/Oddio_Overplay/Revolution_Void/The_Politics_of_Desire/Revolution_Void_-_03_-_Someone_Elses_Memories.mp3 a75431f6f086dce56d08fef3f1493a8e2d6363fa85e07876bf808fa77c858b40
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
