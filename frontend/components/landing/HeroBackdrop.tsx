/**
 * 첫 화면 뒤 장식: 코발트·코랄 빛 번짐과 천천히 흘러가는 편집 트랙 세 줄(클립 조각, 코발트 칸은 고른 구간).
 * 밝은 컬러 섹션(.scene) 위에 깔고, 유리 카드(glass)가 이 위에 놓여 뒤가 흐리게 비친다. 장식이라 화면 읽기 도구에는 숨긴다. 움직임 줄이기 설정이면 멈춘다.
 */
// 제목 뒤를 지나지 않게 위쪽 줄은 두지 않는다. 가운데 줄은 넓은 화면에서 오른쪽(미리보기 패널 뒤)에만 깔아 제목 뒤를 지나지 않게 한다.
const LANES = [
  { top: "50%", x: "hidden lg:block left-[48%] right-0", dur: "95s", reverse: true, clips: [5, 9, 4, 6, 10, 3, 7, 8, 5, 11, 4, 6] },
  { top: "88%", x: "inset-x-0", dur: "80s", reverse: false, clips: [9, 5, 6, 12, 4, 7, 3, 10, 6, 5, 8, 4] },
];
const PICKED = new Set([2, 6, 9]); // 코발트 칸(고른 구간)이 되는 조각 번호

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
      <div className="absolute -right-[15%] -top-[25%] size-[70vmax] rounded-full bg-[radial-gradient(closest-side,rgb(110_139_255/0.35),transparent)]" />
      <div className="absolute -bottom-[30%] -left-[20%] size-[55vmax] rounded-full bg-[radial-gradient(closest-side,rgb(232_69_60/0.14),transparent)]" />
      <div className="absolute inset-0 opacity-60 [mask-image:linear-gradient(90deg,transparent,black_15%,black_85%,transparent)]">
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
