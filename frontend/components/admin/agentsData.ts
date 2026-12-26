/** /admin/agents 에이전트 맵의 정적 데이터. 저장소 파일에서 옮겨 적었다(출처는 항목마다 path). 기록 시점 아래 AGENTS_RECORDED_AT.
 *  타이머 켜짐 여부(off)는 운영 PC의 `systemctl list-timers --all`과 `systemctl --user list-timers --all`로 확인한다. 갱신하면 기록 시점도 바꾼다. */

export const AGENTS_RECORDED_AT = "2026-12-27";

export type Node = { name: string; text: string; path: string };

/** 사용자 지시가 들어오는 곳. 출처: .claude/rules/orchestrator.md, ~/.claude/channels/slack/start.sh */
export const ENTRY: Node[] = [
  { name: "사용자", text: "터미널에서 메인 세션에만 지시해요.", path: "루트 CLAUDE.md" },
  {
    name: "슬랙 DM 세션",
    text: "tmux cutpick-slack에 상주하는 세션. DM으로 받은 지시에 같은 DM으로 답해요.",
    path: "~/.claude/channels/slack/",
  },
];

export const MAIN: Node & { steps: string[] } = {
  name: "메인 세션 · 오케스트레이터",
  text: "요청을 확인 가능한 기준으로 바꾸고, 영역별로 나눠 서브에이전트에게 맡긴 뒤 검증과 PR까지 해요. 큰 코드 수정은 직접 하지 않아요.",
  path: ".claude/rules/orchestrator.md",
  steps: ["이해", "계획", "맡김", "검증", "PR"],
};

/** 출처: .claude/agents/*.md (도구 제한은 각 파일의 disallowedTools·tools) */
export const SUBAGENTS: (Node & { scope: string; limit: string })[] = [
  { name: "backend", text: "FastAPI 라우터, BC, ORM, alembic, 백엔드 테스트", scope: "backend/", limit: "하위 에이전트 못 띄움", path: ".claude/agents/backend.md" },
  { name: "frontend", text: "Next.js 화면, 컴포넌트, lib/api.ts, 계약 타입", scope: "frontend/ · contracts/", limit: "하위 에이전트 못 띄움", path: ".claude/agents/frontend.md" },
  {
    name: "worker",
    text: "GPU 작업자 처리기, 같은 venv의 studio·devlog, 판정 검사",
    scope: "worker/ · studio/ · devlog/ · harness/",
    limit: "하위 에이전트 못 띄움",
    path: ".claude/agents/worker.md",
  },
  { name: "docs-keeper", text: "정의·설계·스펙·계획·검증 기록, 스타 토폴로지 검사 통과", scope: "docs/ · *.md", limit: "하위 에이전트 못 띄움", path: ".claude/agents/docs-keeper.md" },
  { name: "verifier", text: "끝난 변경을 독립 검토하고 검사를 돌려요. 고치지 않아요.", scope: "저장소 전체(읽기)", limit: "읽기·실행만", path: ".claude/agents/verifier.md" },
  { name: "Explore · general-purpose", text: "넓은 탐색과 그 밖의 일. Claude Code 기본 에이전트.", scope: "필요한 곳", limit: "기본 도구", path: ".claude/rules/orchestrator.md" },
];

/** 도구 호출 한 번이 지나는 길과 거기 걸린 훅. 출처: .claude/settings.json, .claude/hooks/ */
export const HOOK_STAGES: { stage: string; event: string; hooks: Node[] }[] = [
  {
    stage: "편집 전",
    event: "PreToolUse · Edit|Write",
    hooks: [{ name: "보호 경로 막기", text: "_template 원본과 이미 커밋된 마이그레이션은 고치지 못해요.", path: ".claude/hooks/guard_protected_paths.py" }],
  },
  {
    stage: "명령·위임 전",
    event: "PreToolUse · Bash|Agent",
    hooks: [{ name: "도구 설명 한국어", text: "도구 설명에 한글이 없으면 실행을 거절해요.", path: ".claude/hooks/guard_korean_description.py" }],
  },
  {
    stage: "편집 뒤",
    event: "PostToolUse · Edit|Write",
    hooks: [{ name: "빠른 검사", text: "편집한 파일 종류에 맞는 검사를 돌리고, 실패하면 바로 알려요.", path: ".claude/hooks/post_edit_checks.py" }],
  },
  {
    stage: "답 끝",
    event: "Stop",
    hooks: [{ name: "답변 한국어", text: "보인 글이 영어 위주면 끝내지 않고 다시 쓰게 해요.", path: ".claude/hooks/guard_korean_reply.py" }],
  },
];

export type Owner = "backend" | "devlog" | "harness" | "studio" | "scripts";

/** 정해진 시각에 도는 systemd 타이머(한국 시간). 출처: {backend,devlog,harness,studio}/deploy/*.timer 의 OnCalendar.
 *  off: 저장소에는 있지만 운영 PC에서 꺼져 있거나 설치되지 않은 타이머와 그 까닭 */
export const DAILY: { hour: number; owner: Owner; name: string; days: string; unit: string; text: string; path: string; off?: string }[] = [
  { hour: 1, owner: "studio", name: "커머스 변형 밤 배치", days: "매일 01:00", unit: "cutpick-studio-variants.timer", text: "07:00까지 변형을 만들고 검사를 통과한 편을 게시 대기열에 넣어요.", path: "studio/deploy/" },
  { hour: 4.5, owner: "backend", name: "운영 DB 백업", days: "매일 04:30", unit: "cutpick-db-backup.timer", text: "age로 암호화해 로컬과 R2에 두고, 기한 지난 기록도 지워요.", path: "backend/deploy/ · backend/scripts/backup_db.sh" },
  { hour: 5.5, owner: "backend", name: "백업 복원 검사", days: "일요일 05:30", unit: "cutpick-db-restore-check.timer", text: "최근 백업을 임시 컨테이너에 되살려 주요 표를 확인해요.", path: "backend/deploy/ · backend/scripts/restore_check.sh" },
  { hour: 6, owner: "harness", name: "매일 설명 릴스", days: "매일 06:00", unit: "cutpick-explainer-daily.timer", text: "지난 실행 뒤 머지된 기능으로 주제를 고르고 사실 대조·판정을 통과한 릴스만 남겨요. 게시는 사람이 해요.", path: "harness/deploy/ · harness/tools/explainer_daily.sh · devlog/explainer/" },
  { hour: 9, owner: "devlog", name: "인스타 인사이트 보고", days: "매일 09:00", unit: "cutpick-devlog-report.timer", text: "최근 게시물 지표를 모아 슬랙과 파일로 보고해요. 월요일은 주간 보고도.", path: "devlog/deploy/ · devlog/insights_report.py" },
  { hour: 9, owner: "harness", name: "README 진행 현황", days: "월요일 09:00", unit: "cutpick-readme-weekly.timer", text: "README 진행 현황을 주마다 갱신해요.", path: "harness/deploy/ · harness/tools/readme_weekly.sh" },
  { hour: 12, owner: "devlog", name: "전후 비교 릴스 게시", days: "매일 12:00", unit: "cutpick-devlog-beforeafter.timer", text: "대기열의 변형·전후 비교 편을 게시 직전 재확인 뒤 올려요.", path: "devlog/deploy/ · devlog/post.py", off: "게시 타이머는 일부러 꺼 둠" },
  { hour: 19, owner: "devlog", name: "개발 일지 만들고 게시", days: "매일 19:00", unit: "cutpick-devlog-post.timer", text: "그날 개발 일지 릴스를 만들고 codex 교차검증 뒤 올려요.", path: "devlog/deploy/ · devlog/post.py", off: "게시 타이머는 일부러 꺼 둠" },
  { hour: 23.92, owner: "devlog", name: "인사이트 모으기·만들기", days: "매일 23:55", unit: "cutpick-devlog-daily.timer", text: "인사이트를 모으고 다음 날 올릴 것을 만들어 둬요.", path: "devlog/deploy/ · devlog/daily.py" },
];

/** 주기로 도는 것과 늘 떠 있는 것, 이벤트로 도는 것 */
export const PERIODIC: { every: string; minutes: number; owner: Owner; name: string; unit: string; text: string; path: string; off?: string }[] = [
  { every: "5분마다", minutes: 5, owner: "scripts", name: "자동 배포", unit: "cutpick-autodeploy.timer", text: "main이 앞서고 CI가 성공했으면 scripts/deploy.sh로 백엔드·작업자를 갱신해요. 백엔드 이미지도 여기서 그 커밋의 GHCR 이미지로 바꿔요(Watchtower 없음, #213).", path: "scripts/deploy/ · scripts/autodeploy.sh" },
  { every: "15분마다", minutes: 15, owner: "backend", name: "관리자 감지 알림", unit: "cutpick-admin-alerts.timer", text: "감지 높음 등급을 슬랙으로 알려요(6시간 중복 방지).", path: "backend/deploy/ · backend/scripts/send_admin_alerts.py", off: "운영 PC에 설치되지 않음" },
];

export const ALWAYS_ON: Node[] = [
  { name: "GPU 작업자", text: "editing_jobs를 폴링해 전처리·분석·구성·렌더를 처리해요.", path: "worker/deploy/cutpick-worker.service" },
  { name: "로컬 LLM(Ollama)", text: "작업자 단계 일부가 쓰는 로컬 모델. 이 PC 안에서만 열려요.", path: "worker/deploy/cutpick-ollama.service" },
  { name: "실패 알림", text: "단위가 실패하면 OnFailure로 단위 이름과 로그 끝을 보내요.", path: "scripts/deploy/cutpick-notify@.service" },
];

export const EVENTS: Node[] = [
  { name: "CI", text: "PR과 main 푸시마다 scripts/check.sh(문서 그래프, 백엔드·작업자 테스트, 화면 타입).", path: ".github/workflows/ci.yml" },
  { name: "Backend image", text: "main의 CI가 성공하면 백엔드 이미지를 GHCR에 올려요(커밋 SHA 태그). 받아서 바꾸는 일은 자동 배포가 해요.", path: ".github/workflows/backend-image.yml" },
  { name: "Vercel", text: "main 푸시마다 화면을 빌드·배포해요.", path: "frontend/" },
];

export const OWNER_LABEL: Record<Owner, string> = {
  studio: "studio",
  backend: "백엔드",
  harness: "harness",
  devlog: "devlog",
  scripts: "배포",
};
