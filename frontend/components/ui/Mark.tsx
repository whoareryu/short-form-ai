import type { ReactNode } from "react";

/**
 * 포인트 문구 부품 셋(2026-12-27). 제목·문구 한 군데를 살릴 때만 쓰고, 한 구간에 하나를 넘기지 않는다(헤더·푸터에는 쓰지 않는다).
 * - Highlight: 형광펜 밑줄. 노랑 칠이 글자 아래쪽을 스치고 지나간다.
 * - Caption: 자막 강조 박스. 노랑 바탕 + 먹색 글자, 숏폼 자막 강조와 같은 모양이다.
 * - Scribble: 손으로 그린 동그라미나 밑줄(SVG). 글자 둘레·아래에 선만 긋는다.
 * 모양·움직임은 globals.css의 mk-* 규칙에 있다. 그려지는 움직임은 한 번뿐이고, 움직임 줄이기 설정이면 처음부터 다 그려진 모습이다.
 * 밝은 구간(.light)에서도 노랑은 칠로만 쓴다: Highlight·Caption의 글자는 밝은 구간에서 먹색이 된다.
 */

/** 형광펜 밑줄. draw면 왼쪽에서 오른쪽으로 한 번 칠해진다. */
export function Highlight({ children, draw = false }: { children: ReactNode; draw?: boolean }) {
  return <mark className={`mk-hl ${draw ? "mk-hl--draw" : ""}`}>{children}</mark>;
}

/** 자막 강조 박스. tilt면 살짝 기울여 손으로 붙인 자막처럼 둔다. */
export function Caption({ children, tilt = false }: { children: ReactNode; tilt?: boolean }) {
  return <mark className={`mk-cap ${tilt ? "mk-cap--tilt" : ""}`}>{children}</mark>;
}

const SCRIBBLE = {
  // 한 바퀴를 조금 넘겨 겹쳐 닫히는 타원(손으로 그린 동그라미)
  circle: { viewBox: "0 0 200 80", d: "M108 6C58 3 10 16 8 40c-2 24 46 36 98 34 50-2 88-16 86-38-2-20-44-32-92-30-26 1-50 7-66 15" },
  // 끝이 살짝 올라가는 손그림 밑줄
  underline: { viewBox: "0 0 200 20", d: "M4 13c34-5 70-8 108-7 30 1 56 3 84-3" },
} as const;

/** 손그림 동그라미·밑줄. 선 색은 currentColor라 className으로 바꾼다(기본은 노랑). */
export function Scribble({
  children,
  shape = "underline",
  className = "text-accent",
}: {
  children: ReactNode;
  shape?: keyof typeof SCRIBBLE;
  className?: string;
}) {
  const s = SCRIBBLE[shape];
  return (
    <span className={`mk-scr mk-scr--${shape}`}>
      <span className="relative">{children}</span>
      <svg aria-hidden="true" viewBox={s.viewBox} preserveAspectRatio="none" className={`mk-scr-svg ${className}`} fill="none">
        <path d={s.d} pathLength={1} stroke="currentColor" strokeWidth={shape === "circle" ? 3 : 4} strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    </span>
  );
}
