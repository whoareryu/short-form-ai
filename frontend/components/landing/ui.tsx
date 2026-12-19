// 첫 화면·카테고리 화면이 함께 쓰는 틀과 버튼.

/** 본문 폭: 헤더(AppHeader contained)와 모든 섹션이 같은 왼쪽·오른쪽 가장자리를 쓴다. */
export const WRAP = "mx-auto w-full max-w-[1200px] px-5 md:px-10";

// 버튼 한 쌍: 주 버튼은 노랑 채움 + 먹색 글자, 보조 버튼은 먹색 카드 바탕 + 선. 누르면 살짝 눌린다(150ms), 마우스가 있는 기기에서만 hover 색이 바뀐다.
const BTN =
  "inline-flex h-12 items-center justify-center gap-2 rounded-[10px] px-6 text-[15px] font-bold no-underline transition-[transform,background-color,border-color] duration-150 ease-[cubic-bezier(0.23,1,0.32,1)] active:scale-[0.97]";
export const PRIMARY = `${BTN} bg-accent text-accent-ink shadow-[0_1px_2px_rgb(15_23_42/0.12)] [@media(hover:hover)]:hover:bg-accent-hover`;
export const SECONDARY = `${BTN} border border-line-strong/50 bg-surface text-fg [@media(hover:hover)]:hover:border-line-strong [@media(hover:hover)]:hover:bg-raised`;

/** 작은 선 아이콘(16px, 선 1.6). 장식이라 화면 읽기 도구에는 숨긴다. */
export function Icon({ d, className = "" }: { d: string; className?: string }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 16 16" className={`size-4 flex-none ${className}`} fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
      <path d={d} />
    </svg>
  );
}
export const ARROW = "M3 8h10M9 4l4 4-4 4";
