import type { JobKind } from "@/contracts/editing";
import { STAGES } from "@/lib/flow";

/** 처리 단계 이름과 설명. 사진 프로젝트(compose·promo_render)는 헤더 단계 "구성"·"만들기"와 같은 이름이다. */
export const STAGE_INFO: Record<JobKind, { name: string; desc: string }> = {
  preprocess: { name: "전처리", desc: "화질·음성 정리" },
  analyze: { name: "분석", desc: "얼굴·음성 인식" },
  plan: { name: "숏폼 구성", desc: "장면 고르고 자르기" },
  render: { name: "렌더링", desc: "자막 입히기" },
  compose: { name: "구성", desc: "사진과 글로 장면 짜기" },
  promo_render: { name: "만들기", desc: "영상 만들기" },
  diary_compose: { name: "구성", desc: "사진·영상 정리하고 장면 짜기" },
  diary_render: { name: "만들기", desc: "영상 이어 붙이기" },
};

type Kind = "done" | "cur" | "todo" | "fail";
const STATUS: Record<Kind, { text: string; color: string }> = {
  done: { text: "✓ 완료", color: "text-fg-muted" },
  cur: { text: "진행 중", color: "text-accent-text" },
  todo: { text: "대기", color: "text-fg-subtle" },
  fail: { text: "실패", color: "text-danger" },
};

/**
 * 01–04 처리 단계 목록. 처리 대기 화면은 current(진행 중 위치), 실패 화면은 failed(실패 위치)를 넘긴다.
 * 모바일(≤640px)에서는 설명과 진행 바를 숨긴 단순 행으로 바뀐다.
 */
export function StageList({
  stages = STAGES,
  current = -1,
  failed = -1,
}: {
  stages?: JobKind[];
  current?: number;
  failed?: number;
}) {
  const processing = failed < 0;
  const upTo = processing ? current : failed;
  return (
    <ol
      aria-live={processing ? "polite" : undefined}
      aria-label="처리 단계"
      className="m-0 flex list-none flex-col border-t border-line p-0"
    >
      {stages.map((stage, i) => {
        const k: Kind = i === failed ? "fail" : i < upTo ? "done" : i === current ? "cur" : "todo";
        const { name, desc } = STAGE_INFO[stage];
        const numColor = k === "fail" ? "text-danger" : k === "cur" ? "text-accent-text" : "text-fg-subtle";
        const nameColor = k === "todo" ? "text-fg-subtle" : k === "fail" ? "text-danger" : "text-fg";
        return (
          <li
            key={stage}
            aria-current={k === "cur" || k === "fail" ? "step" : undefined}
            className={`flex flex-col gap-2.5 border-b border-line last:border-b-0 ${processing ? "py-3.5 md:py-4" : "py-3.5 md:py-[18px]"}`}
          >
            <div className="grid grid-cols-[28px_minmax(0,1fr)_auto] items-center gap-2.5 md:grid-cols-[36px_minmax(0,1fr)_auto] md:gap-3">
              <span className={`font-mono text-xs tabular-nums ${numColor}`}>{String(i + 1).padStart(2, "0")}</span>
              <div className="flex flex-col gap-0.5">
                <span className={`text-[15px] font-semibold md:text-base ${nameColor}`}>{name}</span>
                <span className="hidden text-[13px] text-fg-subtle md:block">{desc}</span>
              </div>
              <span className={`flex items-center gap-1.5 text-[13px] font-semibold md:gap-2 ${STATUS[k].color}`}>
                {k === "cur" && <span aria-hidden="true" className="inline-block size-1.5 rounded-full bg-accent-text" />}
                {k === "fail" && <span aria-hidden="true" className="inline-block size-1.5 rounded-full bg-danger" />}
                {STATUS[k].text}
              </span>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
