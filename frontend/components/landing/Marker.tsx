import type { ReactNode } from "react";

/**
 * 섹션 머리 마커: 편집기 타임라인의 구간 마커처럼 "번호 ── 타임코드 이름"을 한 줄로 둔다(예: 02 ── 00:00:08:00 만드는 순서).
 * 숫자·타임코드는 JetBrains Mono, 이름은 Pretendard다(모노 글꼴에는 한글이 없다). 뜻은 아래 제목이 전하므로 화면 읽기 도구에는 숨긴다.
 */
export function Marker({ n, tc, children, className = "" }: { n: string; tc: string; children: ReactNode; className?: string }) {
  return (
    <p aria-hidden="true" className={`m-0 flex items-center gap-3 text-[13px] text-fg-subtle ${className}`}>
      <span className="font-mono font-semibold tabular-nums text-fg">{n}</span>
      <span className="h-px w-8 bg-line-strong md:w-12" />
      <span className="font-mono tabular-nums">{tc}</span>
      <span className="font-semibold text-fg-muted">{children}</span>
    </p>
  );
}
