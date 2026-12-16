import { ClipCard } from "@/components/landing/ClipCard";
import { HERO } from "@/components/landing/media";

/**
 * 첫 화면 오른쪽: 실제 결과물 다섯 장을 Y축 원 위에 세운 3D 회전 캐러셀(globals.css의 hero-ring·hero-shade·hero-fly).
 * 원이 천천히 돌고, 앞쪽 카드는 원근으로 크고 밝게, 뒤쪽은 작고 어둡게 보인다(뒤로 돈 카드는 영상 대신 어둡게 깐 포스터를 보여 준다).
 * 처음 열 때(인트로가 있으면 끝난 뒤) 카드들이 깊은 곳에서 날아와 자리를 잡는다. 크기는 모두 캐러셀 폭(cqw) 기준이라 좁은 화면에서도 같은 모양이다.
 * 아래 타임라인(편집기처럼 늘 검은 트랙, 노란 재생 헤드)은 긴 원본에서 구간을 골라 숏폼을 만든다는 뜻의 그림이다(카드들의 실제 원본은 여럿이다). 재생 헤드만 계속 훑는다.
 */
const N = HERO.length;
// 가운데 카드(HERO[2])가 처음에 맨 앞에 오도록 돌려 놓는다. 원이 돌며 다음 번호가 차례로 앞에 온다.
const RING = HERO.map((_, i) => HERO[(i + 2) % N]);
const SPIN = 36; // 한 바퀴 초(globals.css의 .hero-ring과 같다)

const PICKS = [
  [0.04, 0.13],
  [0.22, 0.3],
  [0.41, 0.52],
  [0.63, 0.71],
  [0.83, 0.93],
] as const;

export function HeroReel() {
  return (
    <div className="flex w-full flex-col gap-4 select-none">
      <div aria-hidden="true" className="hero-carousel relative aspect-[5/4] w-full">
        <span className="hero-floor absolute inset-x-[12%] bottom-[4%] h-[16%] rounded-[50%]" />
        <div className="hero-scene absolute inset-0">
          <div className="hero-orbit">
            <div className="hero-ring">
              {RING.map((clip, i) => {
                const a = (360 / N) * i;
                // 뒤로 갈수록 어둡게: 움직임 줄이기면 이 값이 그대로 남고, 돌 때는 hero-shade 키프레임이 각도에 맞춰 바꾼다.
                const shade = +((0.72 * (1 - Math.cos((a * Math.PI) / 180))) / 2).toFixed(3); // 서버·브라우저 실수 끝자리 차이로 하이드레이션이 어긋나지 않게 자른다
                return (
                  <div
                    key={clip.name}
                    className="hero-slot"
                    style={
                      {
                        "--a": `${a}deg`,
                        "--fly-d": `${150 + i * 90}ms`,
                        "--shade-d": `${-(((N - i) % N) * SPIN) / N}s`,
                      } as React.CSSProperties
                    }
                  >
                    <div className="hero-fly">
                      <div className="hero-face relative">
                        <ClipCard clip={clip} eager={i === 0 || i === 1 || i === N - 1} compact />
                        <span className="hero-shade pointer-events-none absolute inset-0 rounded-md bg-black" style={{ opacity: shade }} />
                      </div>
                      <div className="hero-face hero-back overflow-hidden rounded-md border border-white/10 bg-media">
                        <img src={`/landing/${clip.name}.jpg`} alt="" width={360} height={640} loading="lazy" className="block size-full object-cover" />
                        <span className="absolute inset-0 bg-black/60" />
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </div>

      <div aria-hidden="true" className="flex flex-col gap-1.5">
        <div className="relative h-7 overflow-x-clip rounded-[3px] bg-media bg-[repeating-linear-gradient(90deg,transparent_0_15px,rgb(255_255_255/0.08)_15px_16px)]">
          {PICKS.map(([a, b]) => (
            <span
              key={a}
              className="absolute inset-y-0 border-x-2 border-cobalt-hi bg-cobalt-hi/30"
              style={{ left: `${a * 100}%`, width: `${(b - a) * 100}%` }}
            />
          ))}
          <span className="hero-head pointer-events-none absolute inset-0">
            <span className="absolute -bottom-1 -top-1.5 left-0 w-0.5 -translate-x-1/2 bg-brand" />
            <span className="absolute -top-2.5 left-0 size-2.5 -translate-x-1/2 rotate-45 bg-brand" />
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
