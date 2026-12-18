#!/usr/bin/env bash
# 여행일지 역지오코딩 표(worker/assets/geo/cities.tsv)를 GeoNames에서 받아 만든다.
# cities15000(인구 15000 이상 도시와 수도, 시간대 열 포함)과 alternateNamesV2의 ko 이름만 쓴다. 표는 위도·경도·이름·시간대
# 4열이다(시간대는 영상 클립의 UTC 촬영 시각을 현지 시각으로 바꾸는 데 쓴다. 예전 3열 표도 읽지만 시간대를 모른다). 출처·라이선스(CC BY 4.0)는
# worker/assets/geo/LICENSES.txt. 표는 git이 무시한다. GeoNames는 날마다 갱신되어 sha256을 고정하지 않는다.
# alternateNamesV2.zip은 약 200MB다(풀지 않고 흘려 읽는다).
set -euo pipefail
cd "$(dirname "$0")/.."
BASE=https://download.geonames.org/export/dump
out=assets/geo/cities.tsv
# 받는 곳은 고정 폴더다. timeout 등으로 중간에 끊겨 남아도 다음 실행이 먼저 지운다(git 무시)
tmp=assets/geo/.download
rm -rf "$tmp"
mkdir -p "$tmp"
trap 'rm -rf "$tmp" "$out.part"' EXIT
trap 'exit 143' TERM INT

for f in cities15000.zip alternateNamesV2.zip; do
  curl -sSfL --connect-timeout 10 --max-time 1800 --retry 3 -o "$tmp/$f" "$BASE/$f"
done
unzip -q -o "$tmp/cities15000.zip" cities15000.txt -d "$tmp"
unzip -p "$tmp/alternateNamesV2.zip" alternateNamesV2.txt |
  .venv/bin/python -I -c 'import sys; sys.path.insert(0, "."); from media.geo import main; sys.exit(main(sys.argv[1:]))' \
    build "$tmp/cities15000.txt" - "$out.part"
mv "$out.part" "$out"
echo "확인: $out"
