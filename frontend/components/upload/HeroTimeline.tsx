import { pctOf, RANGE_TONE, TimelineTrack } from "@/components/Timeline";
import { clock2 } from "@/lib/format";

const LENGTH = 600; // 10분 원본(설명용 그림)
const SWEEP = 1.2; // 재생 헤드가 한 번 지나가는 시간(초)
const PICKS = [
  { start: 50, end: 130 },
  { start: 230, end: 295 },
  { start: 420, end: 515 },
];
const TICKS = [0, 150, 300, 450, 600];

/** 재생 헤드가 그 구간에 닿을 때 나타나게 한다. 움직임 줄이기 설정이면 바로 보인다(globals.css). */
const reveal = (t: number) => ({
  animation: `ecReveal 0.35s ease-out ${((t / LENGTH) * SWEEP).toFixed(2)}s backwards`,
});

/**
 * 첫 화면 타임라인: 10분 원본에서 고른 구간 셋이 각각 9:16 숏폼 하나가 된다는 그림.
 * 실제 영상이 아니라 설명용이라 화면 읽기 도구에는 숨기고, 옆 문장이 뜻을 전한다.
 */
export function HeroTimeline() {
  return (
    <div aria-hidden="true" className="flex flex-col gap-2 overflow-x-clip">
      <div className="flex justify-between font-mono text-[11px] tabular-nums text-fg-subtle">
        {TICKS.map((t) => (
          <span key={t}>{clock2(t)}</span>
        ))}
      </div>
      <TimelineTrack duration={LENGTH} ranges={[]} className="h-9 bg-[repeating-linear-gradient(90deg,transparent_0_23px,var(--color-line)_23px_24px)]">
        {PICKS.map((r) => {
          const left = pctOf(r.start, LENGTH);
          return (
            <span
              key={r.start}
              className={`absolute inset-y-0 ${RANGE_TONE.pick}`}
              style={{ left, width: `calc(${pctOf(r.end, LENGTH)} - ${left})`, ...reveal(r.start) }}
            />
          );
        })}
        {/* 재생 헤드: 왼쪽 끝에서 오른쪽 끝까지 한 번 지나가고 끝에 멈춘다 */}
        <span
          className="pointer-events-none absolute inset-0"
          style={{ transform: "translateX(100%)", animation: `ecSweep ${SWEEP}s cubic-bezier(0.45, 0, 0.55, 1) backwards` }}
        >
          <span className="absolute -bottom-1 -top-1.5 left-0 w-0.5 -translate-x-1/2 bg-accent-text" />
        </span>
      </TimelineTrack>

      {/* 넓은 화면: 구간 아래에 그 구간의 9:16 프레임. 좁은 화면: 프레임 셋을 한 줄로 */}
      <div className="mt-3 flex gap-3 md:relative md:mt-0 md:h-[168px]">
        {PICKS.map((r, i) => (
          <div
            key={r.start}
            className="flex flex-1 flex-col items-center gap-1.5 md:absolute md:top-0 md:w-[78px] md:-translate-x-1/2 md:pt-4"
            style={{ left: pctOf((r.start + r.end) / 2, LENGTH), ...reveal(r.end) }}
          >
            <span className="absolute top-0 hidden h-4 w-px bg-accent-text md:block" />
            <span className="relative aspect-[9/16] w-full max-w-[78px] rounded-sm border border-line bg-media">
              <span className="absolute left-1.5 top-1.5 font-mono text-[10px] text-white/60">{String(i + 1).padStart(2, "0")}</span>
              <span className="absolute inset-x-2 bottom-3 h-[3px] bg-accent" />
            </span>
            <span className="font-mono text-[10px] tabular-nums text-fg-subtle">
              {clock2(r.start)}–{clock2(r.end)}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}
