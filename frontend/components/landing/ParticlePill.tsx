/**
 * 첫 화면 제목 옆 장식: 흩어진 영상 조각(색 점)이 모여 한 줄로 서고 알약(숏폼 한 편)이 된다. 9초에 한 번 되풀이한다.
 * 크기는 글자 크기(em) 기준이라 제목 크기를 따라간다. 움직임은 globals.css의 pill-dot·pill-shell, 움직임 줄이기면 모인 모습에 멈춘다.
 */
const DOTS = [
  { c: "bg-cobalt", x: "-1.6em", y: "-1.1em" },
  { c: "bg-coral", x: "-0.4em", y: "1.2em" },
  { c: "bg-teal-dot", x: "0.5em", y: "-1.4em" },
  { c: "bg-orange", x: "1.4em", y: "0.9em" },
  { c: "bg-cobalt-hi", x: "2.2em", y: "-0.8em" },
  { c: "bg-red", x: "2.9em", y: "1.3em" },
];

export function ParticlePill({ className = "" }: { className?: string }) {
  return (
    <span aria-hidden="true" className={`relative inline-flex h-[0.62em] w-[2.3em] flex-none items-center ${className}`}>
      <span className="pill-shell absolute inset-0 rounded-full border-[0.045em] border-ink bg-white/70" />
      <span className="relative flex w-full items-center justify-between px-[0.16em]">
        {DOTS.map((d, i) => (
          <span
            key={i}
            className={`pill-dot block size-[0.26em] rounded-full ${d.c}`}
            style={{ "--x": d.x, "--y": d.y, "--d": `${i * 0.06}s` } as React.CSSProperties}
          />
        ))}
      </span>
    </span>
  );
}
