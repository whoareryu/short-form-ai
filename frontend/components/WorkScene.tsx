import type { ReactNode } from "react";
import { Sticker } from "@/components/landing/Sticker";

/**
 * 작업 화면의 단계 색(docs/design/frontend-visual.md 0.4). 처리 중·업로드 = 코발트, 인물 선택 = 청록, 자막 검토 = 오렌지,
 * 결과 = 연분홍·코랄, 실패 = 옅은 빨강, 로그인 밖 안내(404·불러오기 실패) = 회색.
 */
export type SceneTone = "cobalt" | "teal" | "orange" | "blush" | "red" | "stone";

const TONE: Record<SceneTone, { bg: string; deco: ReactNode }> = {
  cobalt: {
    bg: "bg-[linear-gradient(180deg,var(--color-cobalt-mist)_0%,#d6e0fa_100%)]",
    deco: (
      <>
        <span className="absolute -right-[12%] -top-[30%] size-[60vmax] rounded-full bg-[radial-gradient(closest-side,rgb(110_139_255/0.4),transparent)]" />
        <Sticker kind="burst" className="sticker-spin absolute -right-12 top-6 size-[130px] text-cobalt-hi/60 md:right-[2%] md:size-[190px]" />
      </>
    ),
  },
  teal: {
    bg: "bg-[linear-gradient(180deg,#f2f7f8_0%,color-mix(in_srgb,var(--color-teal-fog)_38%,white)_100%)]",
    deco: (
      <>
        <span className="absolute -left-[15%] bottom-[-35%] size-[60vmax] rounded-full bg-[radial-gradient(closest-side,color-mix(in_srgb,var(--color-teal-dot)_35%,transparent),transparent)]" />
        <Sticker kind="star" className="absolute -right-10 bottom-10 size-[110px] text-teal-fog/70 md:bottom-12 md:right-[3%] md:size-[150px]" />
      </>
    ),
  },
  orange: {
    bg: "bg-[linear-gradient(180deg,#fff8f0_0%,color-mix(in_srgb,var(--color-orange-hi)_30%,white)_100%)]",
    deco: (
      <>
        <span className="absolute -right-[15%] -top-[35%] size-[55vmax] rounded-full bg-[radial-gradient(closest-side,color-mix(in_srgb,var(--color-orange)_30%,transparent),transparent)]" />
        <Sticker kind="burst" className="sticker-spin absolute -left-12 bottom-6 size-[120px] text-orange/55 md:size-[170px]" />
      </>
    ),
  },
  blush: {
    bg: "bg-[linear-gradient(180deg,var(--color-blush-hi)_0%,var(--color-blush)_100%)]",
    deco: <span className="absolute -right-16 -top-20 size-[220px] rounded-full bg-coral md:-right-24 md:-top-32 md:size-[240px]" />,
  },
  red: {
    bg: "bg-[linear-gradient(180deg,var(--color-paper)_0%,color-mix(in_srgb,var(--color-red)_10%,var(--color-paper))_100%)]",
    deco: (
      <span className="absolute -right-[10%] -top-[30%] size-[55vmax] rounded-full bg-[radial-gradient(closest-side,color-mix(in_srgb,var(--color-red)_16%,transparent),transparent)]" />
    ),
  },
  stone: {
    bg: "bg-[linear-gradient(180deg,var(--color-paper)_0%,var(--color-stone)_100%)]",
    deco: <Sticker kind="star" className="absolute -right-8 top-6 size-[110px] text-cobalt-hi/45 md:right-[4%] md:size-[150px]" />,
  },
};

/**
 * 작업 화면 본문(<main>): 테마와 무관한 밝은 컬러 섹션(.scene) + 단계 색 그라데이션 + 장식 하나.
 * 영상·썸네일 자리는 안에서 그대로 검은 판(bg-media)이다. 장식은 화면 읽기 도구에 숨긴다.
 * overflow-clip이라 안쪽 sticky(인물 선택 요약 패널)가 그대로 붙는다.
 */
export function WorkScene({ tone, className = "", children }: { tone: SceneTone; className?: string; children: ReactNode }) {
  const t = TONE[tone];
  return (
    <main id="main" className={`scene relative isolate flex-1 overflow-clip ${t.bg} ${className}`}>
      <div aria-hidden="true" className="pointer-events-none absolute inset-0 -z-[1] overflow-hidden">
        {t.deco}
      </div>
      {children}
    </main>
  );
}

/** 헤더 + WorkScene을 화면 높이만큼 세로로 쌓는 틀(짧은 화면에서도 아래가 어두운 바탕으로 비지 않게). */
export function WorkPage({ children }: { children: ReactNode }) {
  return <div className="flex min-h-dvh flex-col">{children}</div>;
}
