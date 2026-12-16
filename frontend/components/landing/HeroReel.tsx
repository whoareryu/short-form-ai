import { ClipCard } from "@/components/landing/ClipCard";
import { HERO } from "@/components/landing/media";

/**
 * 첫 화면 오른쪽: 실제 결과물 다섯 장을 Y축 원 위에 세운 3D 회전 캐러셀(globals.css의 hero-carousel·hero-ring).
 * 원은 돌지 않는다. 앞 카드가 정면이고, 나머지는 조금 작고 옅게 어둡게 보인다(뒤로 돈 카드는 영상 대신 어둡게 깐 포스터를 보여 준다).
 * 처음 열 때(인트로가 있으면 끝난 뒤) 묶음 전체가 8px 아래에서 한 번 나타난다(0.4초). 크기는 모두 캐러셀 폭(cqw) 기준이라 좁은 화면에서도 같은 모양이다.
 * 아래 타임라인(편집기처럼 늘 검은 트랙, 노란 재생 헤드)은 긴 원본에서 구간을 골라 숏폼을 만든다는 뜻의 그림이다(카드들의 실제 원본은 여럿이다). 재생 헤드는 셋째 구간 위에 멈춰 있다.
 */
const N = HERO.length;
// 가운데 카드(HERO[2])가 맨 앞(정면)에 오도록 돌려 놓는다.
const RING = HERO.map((_, i) => HERO[(i + 2) % N]);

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
                // 뒤로 갈수록 옅게 어둡게.
                const shade = +((0.4 * (1 - Math.cos((a * Math.PI) / 180))) / 2).toFixed(3); // 서버·브라우저 실수 끝자리 차이로 하이드레이션이 어긋나지 않게 자른다
                return (
                  <div
                    key={clip.name}
                    className="hero-slot"
                    style={{ "--a": `${a}deg` } as React.CSSProperties}
                  >
                    <div className="hero-card">
                      <div className="hero-face relative">
                        <ClipCard clip={clip} eager={i === 0 || i === 1 || i === N - 1} compact />
                        <span className="pointer-events-none absolute inset-0 rounded-md bg-black" style={{ opacity: shade }} />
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
          <span className="pointer-events-none absolute inset-y-0 left-[46%]">
            <span className="absolute -bottom-1 -top-1.5 left-0 w-0.5 -translate-x-1/2 bg-brand" />
            <span className="absolute -top-2.5 left-0 size-2.5 -translate-x-1/2 rotate-45 bg-brand" />
          </span>
        </div>
        <div className="flex justify-between text-[13px] text-fg-subtle">
          <span>긴 원본</span>
          <span>볼 만한 구간만 골라요</span>
        </div>
      </div>
    </div>
  );
}
