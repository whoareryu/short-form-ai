#!/usr/bin/env bash
# 아키파이(구조도 스킬)를 고정한 커밋으로 .claude/skills/archify/에 설치한다. 저장소에는 넣지 않는다(.gitignore).
# 출처: https://github.com/tt-a1i/archify (archify/ 폴더), Apache-2.0(2026년 이전 기여분 MIT). 2026-12-16 원본과 같은지 확인함.
# 뺀 것: modules/(코드 분석 모드, 약 17MB), package-lock.json(개발용). 결과 그림을 만드는 finalize는 이것 없이 동작한다.
# 외부 연결: finalize가 archify.si에 업데이트를 묻는다. 끄려면 ARCHIFY_UPDATE_CHECK_DISABLED=1(아래 사용법).
# 사용: scripts/install-archify.sh  →  구조도 만들기는 docs/ARCHITECTURE.md 끝의 안내
set -euo pipefail
cd "$(dirname "$0")/.."

REPO=https://github.com/tt-a1i/archify
COMMIT=694919b8b402137380e97b4f65f0f9ae244cf622
DEST=.claude/skills/archify

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
git clone -q "$REPO" "$tmp/src"
git -C "$tmp/src" checkout -q "$COMMIT"
test "$(git -C "$tmp/src" rev-parse HEAD)" = "$COMMIT"

rm -rf "$DEST"
mkdir -p "$DEST"
cp -a "$tmp/src/archify/." "$DEST/"
rm -rf "$DEST/modules" "$DEST/package-lock.json"
echo "$REPO@$COMMIT" > "$DEST/SOURCE.txt"
echo "설치함: $DEST ($COMMIT)"
