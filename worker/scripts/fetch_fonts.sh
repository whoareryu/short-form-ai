#!/usr/bin/env bash
# 릴스 화면 글꼴 두 개를 worker/assets/fonts/로 받고 sha256을 확인한다(둘 다 SIL OFL 1.1, 상업 사용 가능).
# - Pretendard SemiBold(자막·보조 글): orioncactus/pretendard v1.3.9, 라이선스 원문 worker/assets/fonts/LICENSE.txt
# - JetBrains Mono Medium(숫자·시각·계정): JetBrains/JetBrainsMono v2.304, 라이선스 원문 worker/assets/fonts/OFL-JetBrainsMono.txt
# 받은 글꼴은 git이 무시한다. 없으면 render/reelstyle.py가 Pretendard ExtraBold(git 포함)로 대신 그린다.
set -euo pipefail
cd "$(dirname "$0")/.."

DIR=assets/fonts

sha256() {
  if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi
}

# 파일 이름  주소  sha256 (2026-12-17 처음 받은 파일 기준)
FILES="
Pretendard-SemiBold.otf https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/packages/pretendard/dist/public/static/Pretendard-SemiBold.otf c89bc43027dc7cde5726e96223376f8eec09302b2fc1f8147fd5b57cfc376118
JetBrainsMono-Medium.ttf https://cdn.jsdelivr.net/gh/JetBrains/JetBrainsMono@v2.304/fonts/ttf/JetBrainsMono-Medium.ttf 31c92d01a8a08528b718a43addf0ad3df0af2ca4b7b3290a452f70f358e14d3d
"

echo "$FILES" | while read -r name url sha; do
  [ -n "$name" ] || continue
  dest="$DIR/$name"
  if [ -f "$dest" ]; then
    got=$(sha256 "$dest")
    if [ "$got" != "$sha" ]; then
      rm -f "$dest"
      echo "sha256 불일치, 파일을 지웠다(다시 실행하면 새로 받는다): $name ($got)" >&2
      exit 1
    fi
  else
    curl -sSfL --connect-timeout 10 --max-time 120 --retry 3 -o "$dest.part" "$url"
    got=$(sha256 "$dest.part")
    if [ "$got" != "$sha" ]; then
      rm -f "$dest.part"
      echo "sha256 불일치, 받은 파일을 지웠다: $name ($got)" >&2
      exit 1
    fi
    mv "$dest.part" "$dest"
  fi
  echo "확인: $name"
done
