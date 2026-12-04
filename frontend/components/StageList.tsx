import type { JobKind } from "@/contracts/editing";
import { STAGES } from "@/lib/flow";

/** 처리 단계 이름과 설명. STAGES(백엔드 작업 종류) 순서와 같다. */
export const STAGE_INFO: Record<JobKind, { name: string; desc: string }> = {
  preprocess: { name: "전처리", desc: "화질·음성 정리" },
  analyze: { name: "분석", desc: "얼굴·번호판·음성 인식" },
  plan: { name: "숏폼 구성", desc: "장면 고르고 자르기" },
  render: { name: "렌더링", desc: "자막·스티커·필터 입히기" },
};

type Kind = "done" | "cur" | "todo" | "fail";
const STATUS: Record<Kind, { text: string; color: string }> = {
  done: { text: "✓ 완료", color: "text-fg-muted" },
  cur: { text: "진행 중", color: "text-accent" },
  todo: { text: "대기", color: "text-fg-subtle" },
  fail: { text: "✕ 실패", color: "text-danger" },
};

/**
 * 01–04 처리 단계 목록. 처리 대기 화면은 current(진행 중 위치), 실패 화면은 failed(실패 위치)를 넘긴다.
 * 모바일(≤640px)에서는 설명과 진행 바를 숨긴 단순 행으로 바뀐다.
 */
export function StageList({ current = -1, failed = -1 }: { current?: number; failed?: number }) {
  const processing = failed < 0;
  const upTo = processing ? current : failed;
  return (
    <ol
      aria-live={processing ? "polite" : undefined}
      aria-label="처리 단계"
      className={`m-0 flex list-none flex-col border-t p-0 ${processing ? "border-line" : "border-line"}`}
    >
      {STAGES.map((stage, i) => {
        const k: Kind = i === failed ? "fail" : i < upTo ? "done" : i === current ? "cur" : "todo";
        const { name, desc } = STAGE_INFO[stage];
        const numColor = k === "fail" ? "text-danger" : k === "cur" ? "text-accent" : "text-fg-subtle";
        const nameColor = k === "todo" ? "text-fg-subtle" : k === "fail" ? "text-danger" : "text-fg";
        return (
          <li
            key={stage}
            aria-current={k === "cur" || k === "fail" ? "step" : undefined}
            className={`flex flex-col gap-2.5 border-b border-line ${processing ? "py-3.5 md:py-4" : "py-3.5 md:py-[18px]"}`}
          >
            <div className="grid grid-cols-[28px_minmax(0,1fr)_auto] items-center gap-2.5 md:grid-cols-[36px_minmax(0,1fr)_auto] md:gap-3">
              <span className={`font-mono text-[11px] md:text-xs ${numColor}`}>{String(i + 1).padStart(2, "0")}</span>
              <div className="flex flex-col gap-0.5">
                <span className={`text-[15px] font-semibold md:text-base ${nameColor}`}>{name}</span>
                <span className="hidden text-[13px] text-fg-subtle md:block">{desc}</span>
              </div>
              <span className={`flex items-center gap-1.5 text-xs font-semibold md:gap-2 md:text-[13px] ${STATUS[k].color}`}>
                {k === "cur" && <span aria-hidden="true" className="inline-block size-2 animate-pulse-sq rounded-full bg-accent" />}
                {STATUS[k].text}
              </span>
            </div>
            {k === "cur" && (
              <div aria-hidden="true" className="ml-12 hidden h-1 overflow-hidden rounded-full bg-accent-soft md:block">
                <div className="h-full w-[40%] animate-bar rounded-full bg-accent" />
              </div>
            )}
          </li>
        );
      })}
    </ol>
  );
}
