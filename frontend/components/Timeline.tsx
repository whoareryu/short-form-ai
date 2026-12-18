import type { ReactNode } from "react";

/** 구간 모양. pick·active = 고른 구간(옅은 노랑 채움 + 양 끝 선), edited = 고친 문장(노랑 테두리만), plain = 나머지. 재생 헤드는 노란 brand-text. */
export type TimelineRange = { start: number; end: number; tone: "pick" | "edited" | "plain" | "active" };

/** 길이 대비 위치를 0~100% 문자열로. 길이를 모르면 왼쪽 끝, 범위 밖은 양 끝으로 자른다. */
export function pctOf(t: number, duration: number): string {
  if (!(duration > 0)) return "0%";
  return `${(Math.min(1, Math.max(0, t / duration)) * 100).toFixed(2)}%`;
}

export const RANGE_TONE: Record<TimelineRange["tone"], string> = {
  pick: "bg-accent-soft border-x-2 border-accent-text",
  active: "bg-accent-soft border-x-2 border-accent-text",
  edited: "border border-accent-text",
  plain: "bg-line-strong/45 border-x border-sunken", // 이웃 구간과 1px 틈을 둬 문장 경계가 보이게 한다
};

/**
 * 편집기 타임라인 막대: 어두운 트랙 위에 구간 블록과 재생 헤드를 그린다.
 * 그림일 뿐이라 화면 읽기 도구에는 숨긴다. 뜻은 쓰는 쪽 글자(시간, 슬라이더 값)가 전한다.
 */
export function TimelineTrack({
  duration,
  ranges,
  playhead,
  className = "h-6",
  children,
}: {
  duration: number;
  ranges: TimelineRange[];
  playhead?: number;
  className?: string;
  children?: ReactNode;
}) {
  return (
    <div className={`relative rounded-sm bg-sunken ${className}`}>
      <div aria-hidden="true" className="absolute inset-0 overflow-hidden rounded-sm">
        {ranges.map((r, i) => {
          const left = pctOf(r.start, duration);
          const right = pctOf(r.end, duration);
          return (
            <span
              key={i}
              className={`absolute inset-y-0 ${RANGE_TONE[r.tone]}`}
              style={{ left, width: `calc(${right} - ${left})` }}
            />
          );
        })}
      </div>
      {playhead !== undefined && (
        <span
          aria-hidden="true"
          className="pointer-events-none absolute -bottom-1 -top-1.5 w-0.5 -translate-x-1/2 bg-brand-text"
          style={{ left: pctOf(playhead, duration) }}
        />
      )}
      {children}
    </div>
  );
}
