import { ClipCard } from "@/components/landing/ClipCard";
import { HERO } from "@/components/landing/media";

/**
 * 첫 화면 오른쪽: 실제 결과물 다섯 장을 부채꼴로 펼친다. 처음 열 때 가운데에 겹쳐 있다가 한 번 펼쳐지고(globals.css의 heroDeal),
 * 아래 타임라인은 긴 원본에서 구간을 골라 숏폼을 만든다는 뜻의 그림이다(카드들의 실제 원본은 여럿이다). 재생 헤드만 계속 훑는다.
 * children(인트로 영상)은 카드 자리(5:4) 위에 겹친다.
 */
const FAN = [
  { left: 0, top: 20, rot: -7 },
  { left: 17.25, top: 10, rot: -3.5 },
  { left: 34.5, top: 3, rot: 0 },
  { left: 51.75, top: 10, rot: 3.5 },
  { left: 69, top: 20, rot: 7 },
].map((f, i) => ({ ...f, clip: HERO[i] }));
// 카드 폭 31%(컨테이너 폭 기준), 9:16이라 높이는 폭의 55.1%다. 컨테이너를 5:4로 두면 높이의 68.9%라 아래 20% 안에 들어간다.
const PICKS = [
  [0.04, 0.13],
  [0.22, 0.3],
  [0.41, 0.52],
  [0.63, 0.71],
  [0.83, 0.93],
] as const;

export function HeroReel({ children }: { children?: React.ReactNode }) {
  return (
    <div className="flex w-full flex-col gap-4 select-none">
      <div className="relative aspect-[5/4] w-full">
        {FAN.map((c, i) => (
          <div
            key={c.clip.name}
            className="hero-deal absolute w-[31%] shadow-[0_18px_40px_rgba(0,0,0,0.35)]"
            style={
              {
                left: `${c.left}%`,
                top: `${c.top}%`,
                zIndex: 3 - Math.abs(i - 2),
                transform: `rotate(${c.rot}deg)`,
                "--deal-x": `${(34.5 - c.left) * 3.2}%`,
                animationDelay: `${120 + Math.abs(i - 2) * 70}ms`,
              } as React.CSSProperties
            }
          >
            <ClipCard clip={c.clip} eager={Math.abs(i - 2) <= 1} compact />
          </div>
        ))}
        {children}
      </div>

      <div aria-hidden="true" className="flex flex-col gap-1.5">
        <div className="relative h-7 overflow-x-clip rounded-[2px] bg-sunken bg-[repeating-linear-gradient(90deg,transparent_0_15px,var(--color-line)_15px_16px)]">
          {PICKS.map(([a, b]) => (
            <span
              key={a}
              className="absolute inset-y-0 border-x-2 border-accent-text bg-accent-soft"
              style={{ left: `${a * 100}%`, width: `${(b - a) * 100}%` }}
            />
          ))}
          <span className="hero-head pointer-events-none absolute inset-0">
            <span className="absolute -bottom-1 -top-1.5 left-0 w-0.5 -translate-x-1/2 bg-accent-text" />
            <span className="absolute -top-2.5 left-0 size-2.5 -translate-x-1/2 rotate-45 bg-accent-text" />
          </span>
        </div>
        <div className="flex justify-between text-[12px] text-fg-subtle">
          <span>긴 원본</span>
          <span>볼 만한 구간만 골라요</span>
        </div>
      </div>
    </div>
  );
}
