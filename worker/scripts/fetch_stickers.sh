#!/usr/bin/env bash
# 스티커 그림 8개(Fluent Emoji 3D PNG, MIT)를 worker/assets/stickers/<태그>.png로 받고 sha256을 확인한다.
# 출처는 커밋으로 고정한 microsoft/fluentui-emoji. 출처·라이선스 원문은 worker/assets/stickers/LICENSES.txt.
# 그림 파일은 git이 무시한다. 설계는 docs/design/worker-style-assets.md 4장. 받기는 사용자 승인됨(2026-12-11).
set -euo pipefail
cd "$(dirname "$0")/.."

DIR=assets/stickers
BASE=https://raw.githubusercontent.com/microsoft/fluentui-emoji/1ffb34c752ecf5d402f04cfb4b392c77f57c54bc/assets

sha256() {
  if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi
}

# 태그  저장소 안 경로(공백은 %20)  sha256 (2026-12-11 처음 받은 파일 기준)
FILES="
laugh Face%20with%20tears%20of%20joy/3D/face_with_tears_of_joy_3d.png 8af20fb0c64c44a8d8c8d047c1410c5e529a37c3158d496832b380198ed2e9c3
clap Clapping%20hands/Default/3D/clapping_hands_3d_default.png 54075bd39fd3e1860ba39898d73e61096c0e0e633ac5e9840beefddaf1d75113
heart Red%20heart/3D/red_heart_3d.png 7218cb9f08ed1ef38fcd83fe699a1125d07f50725f4c87a68cb7c9f4efb3c32b
fire Fire/3D/fire_3d.png d56355132d73df1741edcf37cb4e21ad54f1c46eeb76fa17224607abf4128c3f
surprise Astonished%20face/3D/astonished_face_3d.png 7b4fd7ff6da369b503ad95c4a33e984f6ba1fbd9e08f7851d9d5ad7e67c7c51f
idea Light%20bulb/3D/light_bulb_3d.png df7b09aa18301507e6fb8c279df66d9afa465b6fed3e63d2efa84dacebdbbf79
thumbs_up Thumbs%20up/Default/3D/thumbs_up_3d_default.png a48dbe89a1a16969593db76f5bec45e9e537e0f090e7609caa8d9a3ff598d1d2
question Red%20question%20mark/3D/red_question_mark_3d.png fb2af4458d9bf975a4a3a841e8368c9d7315dc881a3080b3fcbcf522934d4cca
"

mkdir -p "$DIR"
echo "$FILES" | while read -r tag file sha; do
  [ -n "$tag" ] || continue
  name="$DIR/$tag.png"
  if [ -f "$name" ]; then
    got=$(sha256 "$name")
    if [ "$got" != "$sha" ]; then
      rm -f "$name"
      echo "sha256 불일치, 파일을 지웠다(다시 실행하면 새로 받는다): $tag ($got)" >&2
      exit 1
    fi
  else
    # 검증이 끝난 파일만 최종 이름으로 둔다
    curl -sSfL --retry 3 -o "$name.part" "$BASE/$file"
    got=$(sha256 "$name.part")
    if [ "$got" != "$sha" ]; then
      rm -f "$name.part"
      echo "sha256 불일치, 받은 파일을 지웠다: $tag ($got)" >&2
      exit 1
    fi
    mv "$name.part" "$name"
  fi
  echo "확인: $tag"
done
