/**
 * 첫 화면 뒤 장식: 노란 빛 번짐과 천천히 흘러가는 편집 트랙 세 줄(클립 조각, 노란 칸은 고른 구간).
 * 유리 패널(glass-panel)이 이 위에 놓여 뒤가 흐리게 비친다. 장식이라 화면 읽기 도구에는 숨긴다. 움직임 줄이기 설정이면 멈춘다.
 */
// 가운데 줄은 넓은 화면에서 오른쪽(미리보기 패널 뒤)에만 깔아 제목 뒤를 지나지 않게 한다.
const LANES = [
  { top: "9%", x: "inset-x-0", dur: "70s", reverse: false, clips: [7, 4, 11, 5, 9, 3, 8, 6, 12, 4, 7, 5] },
  { top: "50%", x: "hidden lg:block left-[48%] right-0", dur: "95s", reverse: true, clips: [5, 9, 4, 6, 10, 3, 7, 8, 5, 11, 4, 6] },
  { top: "88%", x: "inset-x-0", dur: "80s", reverse: false, clips: [9, 5, 6, 12, 4, 7, 3, 10, 6, 5, 8, 4] },
];
const PICKED = new Set([2, 6, 9]); // 노란 칸(고른 구간)이 되는 조각 번호

function Lane({ clips }: { clips: number[] }) {
  return (
    <div className="flex flex-none gap-1.5 pr-1.5">
      {clips.map((w, i) => (
        <span
          key={i}
          style={{ width: `${w * 22}px` }}
          className={`h-full flex-none rounded-[3px] ${PICKED.has(i) ? "border-2 border-accent-text bg-accent-soft" : "bg-raised"}`}
        />
      ))}
    </div>
  );
}

export function HeroBackdrop() {
  return (
    <div aria-hidden="true" className="pointer-events-none absolute inset-0 -z-10 overflow-hidden">
      <div className="absolute -right-[15%] -top-[25%] size-[70vmax] rounded-full bg-[radial-gradient(closest-side,rgb(242_193_78/0.16),transparent)]" />
      <div className="absolute -bottom-[30%] -left-[20%] size-[55vmax] rounded-full bg-[radial-gradient(closest-side,rgb(242_193_78/0.07),transparent)]" />
      <div className="absolute inset-0 opacity-55 [mask-image:linear-gradient(90deg,transparent,black_15%,black_85%,transparent)]">
        {LANES.map((l) => (
          <div key={l.top} className={`absolute h-9 overflow-hidden md:h-12 ${l.x}`} style={{ top: l.top }}>
            <div className="hero-lane flex h-full w-max" style={{ animationDuration: l.dur, animationDirection: l.reverse ? "reverse" : "normal" }}>
              <Lane clips={l.clips} />
              <Lane clips={l.clips} />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
