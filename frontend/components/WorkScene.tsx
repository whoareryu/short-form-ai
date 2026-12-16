import type { ReactNode } from "react";

/**
 * 작업 화면의 단계 색(docs/design/frontend-visual.md 0.4). 처리 중·업로드 = 코발트, 인물 선택 = 청록, 자막 검토 = 오렌지,
 * 결과 = 코랄, 실패 = 빨강, 로그인 밖 안내(404·불러오기 실패) = 짙은 회색.
 */
export type SceneTone = "cobalt" | "teal" | "orange" | "blush" | "red" | "stone";

// 바탕은 진한 단계 색 하나로 꽉 채운다(흰 글자 4.5:1 이상). --tone은 흰 주 버튼의 글자색이다(globals.css .scene-deep).
// 장식은 오른쪽 위의 조금 더 짙은 같은 색 원 하나(움직이지 않는다).
const TONE: Record<SceneTone, { bg: string; deco: string }> = {
  cobalt: { bg: "bg-cobalt [--tone:var(--color-cobalt)]", deco: "bg-[#2449c4]" },
  teal: { bg: "bg-teal-deep [--tone:var(--color-teal-deep)]", deco: "bg-teal-ink" },
  orange: { bg: "bg-orange-deep [--tone:var(--color-orange-deep)]", deco: "bg-[#a33d08]" },
  blush: { bg: "bg-coral-deep [--tone:var(--color-coral-deep)]", deco: "bg-coral-ink" },
  red: { bg: "bg-red-deep [--tone:var(--color-red-deep)]", deco: "bg-[#9a0f17]" },
  stone: { bg: "bg-slate [--tone:var(--color-slate)]", deco: "bg-[#3a4049]" },
};

/**
 * 작업 화면 본문(<main>): 진한 단계 색 섹션(.scene-deep, 흰 제목·글자) + 장식 하나. 편집 패널은 안에서 흰 판(.glass)이라 어두운 글자로 읽힌다.
 * 영상·썸네일 자리는 그대로 검은 판(bg-media)이다. 장식은 화면 읽기 도구에 숨긴다.
 * overflow-clip이라 안쪽 sticky(인물 선택 요약 패널)가 그대로 붙는다.
 */
export function WorkScene({ tone, className = "", children }: { tone: SceneTone; className?: string; children: ReactNode }) {
  const t = TONE[tone];
  return (
    <main id="main" className={`scene scene-deep relative isolate flex-1 overflow-clip ${t.bg} ${className}`}>
      <div aria-hidden="true" className="pointer-events-none absolute inset-0 -z-[1] overflow-hidden">
        <span className={`absolute -right-[18%] -top-[40%] size-[60vmax] rounded-full ${t.deco}`} />
      </div>
      {children}
    </main>
  );
}

/** 헤더 + WorkScene을 화면 높이만큼 세로로 쌓는 틀(짧은 화면에서도 아래가 빈 바탕으로 남지 않게). */
export function WorkPage({ children }: { children: ReactNode }) {
  return <div className="flex min-h-dvh flex-col">{children}</div>;
}
