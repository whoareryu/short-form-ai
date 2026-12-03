import type { CSSProperties } from "react";
import { Logo } from "@/components/Logo";
import type { StepperState } from "@/lib/flow";

const LABELS = ["업로드", "인물 선택", "자막 검토", "결과"];
const A = "var(--color-accent)";
const D = "var(--color-danger)";

type Kind = "done" | "cur" | "todo" | "skip" | "fail";
const STYLE: Record<Kind, { dotBg: string; dotFg: string; border: string; dashed?: boolean; label: string; seg: string; sr: string; sub?: string }> = {
  done: { dotBg: "transparent", dotFg: A, border: A, label: "#ADA9A1", seg: A, sr: ", 완료" },
  cur: { dotBg: A, dotFg: "#121110", border: A, label: "#F5F3EE", seg: A, sr: ", 현재 단계" },
  todo: { dotBg: "transparent", dotFg: "#9A958C", border: "rgba(255,255,255,0.4)", label: "#9A958C", seg: "rgba(255,255,255,0.24)", sr: ", 예정" },
  skip: {
    dotBg: "transparent", dotFg: "#9A958C", border: "rgba(255,255,255,0.5)", dashed: true, label: "#9A958C",
    seg: "repeating-linear-gradient(90deg,rgba(255,255,255,0.5) 0 3px,transparent 3px 6px)", sr: ", 건너뜀 (음성 없음)", sub: "건너뜀 · 음성 없음",
  },
  fail: { dotBg: D, dotFg: "#121110", border: D, label: D, seg: D, sr: ", 실패", sub: "실패" },
};

function kindOf(i: number, { step, skipped, failedAt }: StepperState): Kind {
  if (i === failedAt) return "fail";
  if (skipped && i === 2) return "skip";
  return i < step ? "done" : i === step ? "cur" : "todo";
}

const glyph = (k: Kind, i: number) => (k === "done" ? "✓" : k === "skip" ? "–" : k === "fail" ? "!" : String(i + 1));
const SR = "absolute h-px w-px overflow-hidden whitespace-nowrap [clip-path:inset(50%)]";

/** 공통 헤더. stepper가 없으면(404 등) 단계 표시를 숨긴다. project는 헤더 칩에 보일 짧은 번호. */
export function AppHeader({ stepper, project }: { stepper?: StepperState; project?: string }) {
  const kinds = stepper ? LABELS.map((_, i) => kindOf(i, stepper)) : [];
  const failed = stepper && stepper.failedAt >= 0;
  const cur = stepper ? (failed ? stepper.failedAt : stepper.step) : 0;

  return (
    <header className="relative flex flex-col border-b border-line">
      <a
        href="#main"
        className={`left-4 top-2 z-[2] bg-fg px-3.5 py-2 text-sm font-bold text-bg no-underline ${SR} focus:h-auto focus:w-auto focus:[clip-path:none]`}
      >
        본문 바로가기
      </a>

      {/* 데스크톱 */}
      <div className="hidden min-h-10 grid-cols-[200px_minmax(0,1fr)_200px] items-center gap-6 px-10 py-[18px] md:grid">
        <Logo />
        <nav aria-label="진행 단계" className="flex justify-center">
          {stepper && (
            <ol className="m-0 flex list-none items-center gap-3.5 p-0">
              {kinds.map((k, i) => {
                const s = STYLE[k];
                return (
                  <li key={i} aria-current={k === "cur" || k === "fail" ? "step" : undefined} className="flex items-center gap-3.5">
                    <div className="flex items-center gap-2.5">
                      <span
                        aria-hidden="true"
                        className="box-border grid size-[26px] place-items-center text-xs font-bold"
                        style={{ background: s.dotBg, color: s.dotFg, border: `1.5px ${s.dashed ? "dashed" : "solid"} ${s.border}` }}
                      >
                        {glyph(k, i)}
                      </span>
                      <div className="flex flex-col gap-px">
                        <span
                          className="whitespace-nowrap text-sm font-semibold"
                          style={{ color: s.label, textDecoration: k === "skip" ? "line-through" : "none" }}
                        >
                          {LABELS[i]}
                          <span className={SR}>{s.sr}</span>
                        </span>
                        {s.sub && (
                          <span aria-hidden="true" className="whitespace-nowrap text-[11px]" style={{ color: k === "fail" ? D : "#9A958C" }}>
                            {s.sub}
                          </span>
                        )}
                      </div>
                    </div>
                    {i < 3 && (
                      <span aria-hidden="true" className="h-px w-10" style={{ background: i < stepper.step ? A : "rgba(255,255,255,0.24)" }} />
                    )}
                  </li>
                );
              })}
            </ol>
          )}
        </nav>
        <div className="flex justify-end">
          {project && (
            <span className="whitespace-nowrap border border-white/20 px-3 py-2 font-mono text-xs text-fg-muted">
              <span className={SR}>프로젝트 번호 </span>#{project}
            </span>
          )}
        </div>
      </div>

      {/* 모바일(≤ 640px) */}
      <div className="flex flex-col gap-3.5 px-5 py-3.5 md:hidden">
        <div className="flex items-center justify-between">
          <Logo small />
          {project && (
            <span className="border border-white/20 px-2.5 py-1.5 font-mono text-xs text-fg-muted">
              <span className={SR}>프로젝트 번호 </span>#{project}
            </span>
          )}
        </div>
        {stepper && (
          <nav aria-label="진행 단계" className="flex flex-col gap-2">
            <div className="flex items-baseline justify-between text-sm">
              <span className="font-semibold" style={{ color: failed ? D : "#F5F3EE" }} aria-current="step">
                {failed ? `${LABELS[stepper.failedAt]} · 실패` : LABELS[stepper.step]}
              </span>
              <span className="font-mono text-xs text-fg-subtle">{cur + 1} / 4 단계</span>
            </div>
            <div aria-hidden="true" className="flex gap-1">
              {kinds.map((k, i) => (
                <span key={i} className="h-1 flex-1" style={{ background: STYLE[k].seg } as CSSProperties} />
              ))}
            </div>
            {stepper.skipped && <span className="text-xs text-fg-muted">자막 검토는 음성이 없어 건너뛰었어요</span>}
          </nav>
        )}
      </div>
    </header>
  );
}
