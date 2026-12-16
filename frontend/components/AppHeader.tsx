import { AuthMenu } from "@/components/AuthMenu";
import { Logo } from "@/components/Logo";
import { NicknameGate } from "@/components/NicknameGate";
import { ThemeToggle } from "@/components/ThemeToggle";
import type { StepperState } from "@/lib/flow";

const LABELS = ["업로드", "인물 선택", "자막 검토", "결과"];

type Kind = "done" | "cur" | "todo" | "skip" | "fail";
// 색은 토큰 클래스로만 정한다. 지금 단계는 그 단계 색 밑줄(업로드 코발트 · 인물 선택 청록 · 자막 검토 오렌지 · 결과 코랄), 실패는 danger 점.
// 단계 색은 밝은 헤더(흰 바탕) 위에서 선 3:1 이상이다. 단계 표시는 밝은 헤더에서만 보인다.
const TONE = [
  { line: "border-accent-text", seg: "bg-accent-text", dot: "bg-accent-text" },
  { line: "border-teal", seg: "bg-teal", dot: "bg-teal" },
  { line: "border-orange-ink", seg: "bg-orange-ink", dot: "bg-orange-ink" },
  { line: "border-coral-ink", seg: "bg-coral-ink", dot: "bg-coral-ink" },
];
const STYLE: Record<Kind, { text: string; seg: string; sr: string; sub?: string }> = {
  done: { text: "text-fg-muted", seg: "", sr: ", 완료" },
  cur: { text: "text-fg", seg: "", sr: ", 현재 단계" },
  todo: { text: "text-fg-subtle", seg: "bg-line-strong", sr: ", 예정" },
  skip: { text: "text-fg-subtle", seg: "bg-line", sr: ", 건너뜀 (음성 없음)", sub: "건너뜀" },
  fail: { text: "text-danger border-danger", seg: "bg-danger", sr: ", 실패", sub: "실패" },
};

function kindOf(i: number, { step, skipped, failedAt }: StepperState): Kind {
  if (i === failedAt) return "fail";
  if (skipped && i === 2) return "skip";
  return i < step ? "done" : i === step ? "cur" : "todo";
}

const SR = "absolute h-px w-px overflow-hidden whitespace-nowrap [clip-path:inset(50%)]";

function ProjectChip({ project, className = "" }: { project: string; className?: string }) {
  return (
    <span className={`${className} whitespace-nowrap rounded-md border border-line px-3 py-2 font-mono text-xs text-fg-muted`}>
      <span className={SR}>프로젝트 번호 </span>#{project}
    </span>
  );
}

/**
 * 공통 헤더. stepper가 없으면(404 등) 단계 표시를 숨긴다. project는 헤더 칩에 보일 짧은 번호.
 * tone은 지금 단계의 색을 다른 단계 색(TONE 번호)으로 바꾼다. 처리 중 화면은 늘 코발트라 헤더도 맞춘다.
 * light면 밝은 컬러 화면(첫 화면, 업로드)용으로 테마와 무관하게 밝은 유리 막대가 된다.
 */
export function AppHeader({ stepper, project, light = false, tone }: { stepper?: StepperState; project?: string; light?: boolean; tone?: number }) {
  const labels = stepper?.labels ?? LABELS;
  const kinds = stepper ? labels.map((_, i) => kindOf(i, stepper)) : [];
  const failed = stepper && stepper.failedAt >= 0;
  const cur = stepper ? (failed ? stepper.failedAt : stepper.step) : 0;

  return (
    <header
      className={`sticky top-0 z-10 flex flex-col border-b border-line ${light ? "scene bg-white/95 backdrop-blur-xl [--color-surface:#ffffff]" : "bg-surface"}`}
    >
      <a
        href="#main"
        className={`left-4 top-2 z-[2] rounded-md bg-fg px-3.5 py-2 text-sm font-bold text-bg no-underline ${SR} focus:h-auto focus:w-auto focus:[clip-path:none]`}
      >
        본문 바로가기
      </a>

      {/* 데스크톱 */}
      <div className="hidden min-h-10 grid-cols-[1fr_auto_1fr] items-center gap-6 px-10 py-2.5 md:grid">
        <Logo />
        <nav aria-label="진행 단계" className="flex justify-center">
          {stepper && (
            <ol className="m-0 flex list-none flex-wrap items-center justify-center gap-x-2.5 p-0 text-sm">
              {kinds.map((k, i) => {
                const s = STYLE[k];
                return (
                  <li key={i} className="flex items-center gap-2.5">
                    {i > 0 && (
                      <span aria-hidden="true" className="text-fg-subtle">
                        ›
                      </span>
                    )}
                    <span
                      aria-current={k === "cur" || k === "fail" ? "step" : undefined}
                      className={`flex items-center gap-1.5 whitespace-nowrap border-b-2 py-2 font-semibold ${k === "cur" ? TONE[tone ?? i].line : k === "fail" ? "" : "border-transparent"} ${s.text}`}
                    >
                      {k === "fail" && <span aria-hidden="true" className="size-1.5 rounded-full bg-danger" />}
                      {(k === "done" || k === "cur") && <span aria-hidden="true" className={`size-1.5 rounded-full ${TONE[k === "cur" ? (tone ?? i) : i].dot}`} />}
                      <span className={k === "skip" ? "line-through" : ""}>{labels[i]}</span>
                      <span className={SR}>{s.sr}</span>
                      {s.sub && (
                        <span aria-hidden="true" className="text-[11px] font-medium">
                          {s.sub}
                        </span>
                      )}
                    </span>
                  </li>
                );
              })}
            </ol>
          )}
        </nav>
        <div className="flex items-center justify-end gap-2">
          {project && <ProjectChip project={project} className="hidden lg:inline" />}
          <AuthMenu />
          <ThemeToggle />
        </div>
      </div>

      {/* 모바일(< 768px, md 미만) */}
      <div className="flex flex-col gap-3.5 px-5 py-3 md:hidden">
        <div className="flex items-center justify-between gap-2">
          <Logo small />
          <div className="flex min-w-0 items-center gap-2">
            {/* 아주 좁은 화면(< 400px)에서는 프로젝트 번호를 빼서 넘치지 않게 한다 */}
            {project && <ProjectChip project={project} className="hidden min-[400px]:inline" />}
            <AuthMenu />
            <ThemeToggle />
          </div>
        </div>
        {stepper && (
          <nav aria-label="진행 단계" className="flex flex-col gap-2">
            <div className="flex items-baseline justify-between text-sm">
              <span className={`font-bold ${failed ? "text-danger" : "text-fg"}`} aria-current="step">
                {failed ? `${labels[stepper.failedAt]} · 실패` : labels[stepper.step]}
              </span>
              <span className="font-mono text-xs tabular-nums text-fg-subtle">{cur + 1} / 4 단계</span>
            </div>
            <div aria-hidden="true" className="flex gap-1">
              {kinds.map((k, i) => (
                <span key={i} className={`h-1 flex-1 ${k === "cur" ? TONE[tone ?? i].seg : k === "done" ? TONE[i].seg : STYLE[k].seg}`} />
              ))}
            </div>
            {stepper.skipped && <span className="text-xs text-fg-muted">자막 검토는 음성이 없어 건너뛰었어요</span>}
          </nav>
        )}
      </div>
      <NicknameGate />
    </header>
  );
}
