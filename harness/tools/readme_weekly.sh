#!/usr/bin/env bash
# README 진행 현황 주간 갱신. 사용자 타이머 cutpick-readme-weekly.timer가 매주 월 09:00(한국)에 부른다.
# 전용 클론(~/.cache/cutpick-readme)을 origin/main에 맞춘 뒤 harness/tools/update_readme_progress.py를 돌리고,
# 바뀌었으면 사용자 gh 계정으로 PR을 만들어 자동 머지(squash)를 건다. 사용자 계정 PR이라 CI(check)가 평소처럼 돈다.
# (GitHub Actions 봇이 만든 PR은 필수 검사 check와 연결되지 않아 머지되지 않았다.)
set -euo pipefail
REPO="${CUTPICK_README_REPO:-whoareryu/short-form-ai}"
DIR="${CUTPICK_README_DIR:-$HOME/.cache/cutpick-readme}"
if [ ! -d "$DIR/.git" ]; then
  gh repo clone "$REPO" "$DIR" -- -q
fi
cd "$DIR"
git fetch -q origin
git checkout -q -B main origin/main
python3 -I harness/tools/update_readme_progress.py --repo "$REPO"
if git diff --quiet -- README.md; then
  echo "README 진행 현황이 그대로라 PR을 만들지 않는다"
  exit 0
fi
day="$(TZ=Asia/Seoul date +%Y%m%d)"
branch="chore/readme-progress-${day}"
if git ls-remote --exit-code --heads origin "$branch" >/dev/null; then
  echo "브랜치 $branch 가 이미 있어 건너뛴다"
  exit 0
fi
git switch -q -c "$branch"
git commit -q -m "docs: README 진행 현황 갱신 (${day})" -- README.md
git push -q -u origin "$branch"
gh pr create --repo "$REPO" --base main --head "$branch" \
  --title "docs: README 진행 현황 갱신 (${day})" \
  --body "README 진행 현황 영역을 \`harness/tools/update_readme_progress.py\`로 다시 채웠다(운영 PC 사용자 타이머 \`cutpick-readme-weekly\`)."
gh pr merge --repo "$REPO" "$branch" --auto --squash
