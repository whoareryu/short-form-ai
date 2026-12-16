import type { ReactNode } from "react";

/**
 * 작업 화면 본문(<main>): 오프화이트 바탕(paper, docs/design/frontend-visual.md 2026-12-17 "밝은 모던 스튜디오"). 단계마다 색을 바꾸지 않고,
 * 단계 구분은 헤더의 단계 표시가 한다. 편집 패널은 흰 카드(.panel, rounded-2xl), 영상·썸네일 자리는 어두운 판(bg-media)이다.
 * overflow-clip이라 안쪽 sticky(인물 선택 요약 패널)가 그대로 붙는다.
 */
export function WorkScene({ className = "", children }: { className?: string; children: ReactNode }) {
  return <main id="main" className={`scene relative isolate flex-1 overflow-clip bg-paper ${className}`}>{children}</main>;
}

/** 헤더 + WorkScene을 화면 높이만큼 세로로 쌓는 틀(짧은 화면에서도 아래가 빈 바탕으로 남지 않게). */
export function WorkPage({ children }: { children: ReactNode }) {
  return <div className="flex min-h-dvh flex-col">{children}</div>;
}
