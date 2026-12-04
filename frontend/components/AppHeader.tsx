import { AuthMenu } from "@/components/AuthMenu";
import { Logo } from "@/components/Logo";
import { NicknameGate } from "@/components/NicknameGate";
import { ThemeToggle } from "@/components/ThemeToggle";
import type { StepperState } from "@/lib/flow";

const LABELS = ["업로드", "인물 선택", "자막 검토", "결과"];

type Kind = "done" | "cur" | "todo" | "skip" | "fail";
// 색은 토큰 클래스로만 정한다(밝은 화면·나이트 모드 공용).
const STYLE: Record<Kind, { pill: string; dot: string; seg: string; sr: string; sub?: string }> = {
  done: { pill: "border-line bg-surface text-fg", dot: "bg-accent text-accent-ink", seg: "bg-accent", sr: ", 완료" },
  cur: { pill: "border-accent bg-accent-soft text-accent", dot: "bg-accent text-accent-ink", seg: "bg-accent", sr: ", 현재 단계" },
  todo: { pill: "border-line bg-surface text-fg-subtle", dot: "bg-raised text-fg-subtle", seg: "bg-line", sr: ", 예정" },
  skip: {
    pill: "border-dashed border-line-strong bg-surface text-fg-subtle",
    dot: "bg-raised text-fg-subtle",
    seg: "bg-line-strong",
    sr: ", 건너뜀 (음성 없음)",
    sub: "건너뜀 · 음성 없음",
  },
  fail: { pill: "border-danger bg-danger-soft text-danger", dot: "bg-danger text-accent-ink", seg: "bg-danger", sr: ", 실패", sub: "실패" },
};

function kindOf(i: number, { step, skipped, failedAt }: StepperState): Kind {
  if (i === failedAt) return "fail";
  if (skipped && i === 2) return "skip";
  return i < step ? "done" : i === step ? "cur" : "todo";
}

const glyph = (k: Kind, i: number) => (k === "done" ? "✓" : k === "skip" ? "–" : k === "fail" ? "!" : String(i + 1));
const SR = "absolute h-px w-px overflow-hidden whitespace-nowrap [clip-path:inset(50%)]";

function ProjectChip({ project, className = "" }: { project: string; className?: string }) {
  return (
    <span className={`${className} whitespace-nowrap rounded-lg border border-line bg-surface/70 px-3 py-2 font-mono text-xs text-fg-muted`}>
      <span className={SR}>프로젝트 번호 </span>#{project}
    </span>
  );
}

/** 공통 헤더. stepper가 없으면(404 등) 단계 표시를 숨긴다. project는 헤더 칩에 보일 짧은 번호. */
export function AppHeader({ stepper, project }: { stepper?: StepperState; project?: string }) {
  const kinds = stepper ? LABELS.map((_, i) => kindOf(i, stepper)) : [];
  const failed = stepper && stepper.failedAt >= 0;
  const cur = stepper ? (failed ? stepper.failedAt : stepper.step) : 0;

  return (
    <header className="sticky top-0 z-10 flex flex-col border-b border-glass-line glass">
      <a
        href="#main"
        className={`left-4 top-2 z-[2] rounded-lg bg-fg px-3.5 py-2 text-sm font-bold text-bg no-underline ${SR} focus:h-auto focus:w-auto focus:[clip-path:none]`}
      >
        본문 바로가기
      </a>

      {/* 데스크톱 */}
      <div className="hidden min-h-10 grid-cols-[1fr_auto_1fr] items-center gap-6 px-10 py-3.5 md:grid">
        <Logo />
        <nav aria-label="진행 단계" className="flex justify-center">
          {stepper && (
            <ol className="m-0 flex list-none flex-wrap items-center justify-center gap-2 p-0">
              {kinds.map((k, i) => {
                const s = STYLE[k];
                return (
                  <li
                    key={i}
                    aria-current={k === "cur" || k === "fail" ? "step" : undefined}
                    className={`flex items-center gap-2 rounded-lg border py-1.5 pl-1.5 pr-3.5 text-sm font-bold ${s.pill}`}
                  >
                    <span aria-hidden="true" className={`grid size-6 flex-none place-items-center rounded-full text-xs ${s.dot}`}>
                      {glyph(k, i)}
                    </span>
                    <span className={`whitespace-nowrap ${k === "skip" ? "line-through" : ""}`}>
                      {LABELS[i]}
                      <span className={SR}>{s.sr}</span>
                    </span>
                    {s.sub && (
                      <span aria-hidden="true" className="whitespace-nowrap text-[11px] font-medium">
                        {s.sub}
                      </span>
                    )}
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
                {failed ? `${LABELS[stepper.failedAt]} · 실패` : LABELS[stepper.step]}
              </span>
              <span className="font-mono text-xs text-fg-subtle">{cur + 1} / 4 단계</span>
            </div>
            <div aria-hidden="true" className="flex gap-1">
              {kinds.map((k, i) => (
                <span key={i} className={`h-1.5 flex-1 rounded-full ${STYLE[k].seg}`} />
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
