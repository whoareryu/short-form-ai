import Link from "next/link";
import { AuthMenu } from "@/components/AuthMenu";
import { Logo } from "@/components/Logo";
import { NicknameGate } from "@/components/NicknameGate";
import { CATEGORIES, type CategorySlug } from "@/components/landing/categories";
import type { StepperState } from "@/lib/flow";

const LABELS = ["업로드", "인물 선택", "자막 검토", "결과"];

type Kind = "done" | "cur" | "todo" | "skip" | "fail";
// 색은 토큰 클래스로만 정한다. 지금 단계는 코발트 밑줄과 점, 지난 단계는 먹색 점, 실패는 danger 점(2026-12-17부터 단계마다 색을 나누지 않는다).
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
 * 카테고리 메뉴(첫 화면·카테고리 화면·404). 넓은 화면은 가운데 한 줄, 좁은 화면은 로고 아래 네 칸.
 * 준비 중인 카테고리는 옅은 글자와 "준비 중" 표시를 단다(좁은 화면은 점). 지금 보는 카테고리는 먹색 밑줄.
 */
function CategoryNav({ current, mobile = false }: { current?: CategorySlug; mobile?: boolean }) {
  return (
    <nav aria-label="카테고리" className={mobile ? "-mx-1" : "flex justify-center"}>
      <ul className={`m-0 list-none p-0 ${mobile ? "grid grid-cols-4" : "flex items-center gap-1"}`}>
        {CATEGORIES.map((c) => {
          const on = c.slug === current;
          return (
            <li key={c.slug} className="min-w-0">
              <Link
                href={`/c/${c.slug}`}
                aria-current={on ? "page" : undefined}
                className={`relative flex items-center justify-center gap-1.5 whitespace-nowrap font-semibold no-underline transition-colors duration-150 ${mobile ? "h-10 px-1 text-[13px]" : "h-11 px-2.5 text-[15px] lg:px-3"} ${on ? "text-fg" : c.ready ? "text-fg-muted [@media(hover:hover)]:hover:text-fg" : "text-fg-subtle [@media(hover:hover)]:hover:text-fg-muted"}`}
              >
                {c.name}
                {!c.ready &&
                  (mobile ? (
                    <span aria-hidden="true" className="size-1 flex-none rounded-full bg-off" />
                  ) : (
                    <>
                      <span aria-hidden="true" className="size-1 flex-none rounded-full bg-off lg:hidden" />
                      <span aria-hidden="true" className="hidden rounded-full border border-line px-1.5 py-0.5 text-[10px] font-medium leading-none text-fg-subtle lg:inline-block">
                        준비 중
                      </span>
                    </>
                  ))}
                {!c.ready && <span className={SR}>, 준비 중</span>}
                <span aria-hidden="true" className={`absolute inset-x-3 bottom-0 h-0.5 bg-fg transition-opacity duration-150 ${on ? "opacity-100" : "opacity-0"}`} />
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

/**
 * 공통 헤더. stepper가 없으면(404 등) 단계 표시를 숨긴다. project는 헤더 칩에 보일 짧은 번호.
 * light면 밝은 화면(첫 화면, 업로드, 작업 화면)용으로 반투명 흰 막대 + 뒤 흐림(backdrop-blur)이 된다.
 * contained면 안쪽 폭을 첫 화면 본문과 같은 1200px로 묶어 로고·메뉴가 본문 가장자리와 맞는다.
 * nav면 단계 표시 자리에 카테고리 메뉴를 둔다(true 또는 지금 보는 카테고리). stepper와 함께 쓰지 않는다.
 */
export function AppHeader({
  stepper,
  project,
  light = false,
  contained = false,
  nav,
}: {
  stepper?: StepperState;
  project?: string;
  light?: boolean;
  contained?: boolean;
  nav?: CategorySlug | true;
}) {
  const current = nav === true ? undefined : nav;
  const labels = stepper?.labels ?? LABELS;
  const kinds = stepper ? labels.map((_, i) => kindOf(i, stepper)) : [];
  const failed = stepper && stepper.failedAt >= 0;
  const cur = stepper ? (failed ? stepper.failedAt : stepper.step) : 0;

  return (
    <header
      className={`sticky top-0 z-30 flex flex-col border-b border-line ${light ? "scene bg-white/80 backdrop-blur-md backdrop-saturate-150" : "bg-surface"}`}
    >
      <a
        href="#main"
        className={`left-4 top-2 z-[2] rounded-md bg-fg px-3.5 py-2 text-sm font-bold text-bg no-underline ${SR} focus:h-auto focus:w-auto focus:[clip-path:none]`}
      >
        본문 바로가기
      </a>

      {/* 데스크톱 */}
      <div className={`hidden h-16 w-full grid-cols-[1fr_auto_1fr] items-center gap-6 px-10 md:grid ${contained ? "mx-auto max-w-[1200px]" : ""}`}>
        <Logo />
        {nav && !stepper ? (
          <CategoryNav current={current} />
        ) : (
        <nav aria-label="진행 단계" className="flex justify-center">
          {stepper && (
            <ol className="m-0 flex list-none flex-wrap items-center justify-center gap-x-2.5 p-0 text-sm">
              {kinds.map((k, i) => {
                const s = STYLE[k];
                return (
                  <li key={i} className="flex items-center gap-2.5">
                    {i > 0 && (
                      <svg aria-hidden="true" viewBox="0 0 16 16" className="size-3.5 text-fg-subtle" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
                        <path d="M6 3.5 10.5 8 6 12.5" />
                      </svg>
                    )}
                    <span
                      aria-current={k === "cur" || k === "fail" ? "step" : undefined}
                      className={`flex items-center gap-1.5 whitespace-nowrap border-b-2 py-2 font-semibold ${k === "cur" ? "border-accent-text" : k === "fail" ? "" : "border-transparent"} ${s.text}`}
                    >
                      {k === "fail" && <span aria-hidden="true" className="size-1.5 rounded-full bg-danger" />}
                      {(k === "done" || k === "cur") && <span aria-hidden="true" className={`size-1.5 rounded-full ${k === "cur" ? "bg-accent-text" : "bg-fg-muted"}`} />}
                      <span className={k === "skip" ? "line-through" : ""}>{labels[i]}</span>
                      <span className={SR}>{s.sr}</span>
                      {s.sub && (
                        <span aria-hidden="true" className="text-xs font-medium">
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
        )}
        <div className="flex items-center justify-end gap-2">
          {project && <ProjectChip project={project} className="hidden lg:inline" />}
          <AuthMenu />
        </div>
      </div>

      {/* 모바일(< 768px, md 미만) */}
      <div className="flex flex-col gap-3.5 px-5 py-2.5 md:hidden">
        <div className="flex h-11 items-center justify-between gap-2">
          <Logo small />
          <div className="flex min-w-0 items-center gap-2">
            {/* 아주 좁은 화면(< 400px)에서는 프로젝트 번호를 빼서 넘치지 않게 한다 */}
            {project && <ProjectChip project={project} className="hidden min-[400px]:inline" />}
            <AuthMenu />
          </div>
        </div>
        {nav && !stepper && <CategoryNav current={current} mobile />}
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
                <span key={i} className={`h-1 flex-1 ${k === "cur" ? "bg-accent-text" : k === "done" ? "bg-fg-muted" : STYLE[k].seg}`} />
              ))}
            </div>
            {stepper.skipped && <span className="text-[13px] text-fg-muted">자막 검토는 음성이 없어 건너뛰었어요</span>}
          </nav>
        )}
      </div>
      <NicknameGate />
    </header>
  );
}
