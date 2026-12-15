import { cueCss, play, type Cue } from "@/components/landing/cue";

/**
 * 사진 홍보 영상 그림: 사진 세 장이 차례로 골라져 9:16 화면에 천천히 확대되며 들어가고, 끝에 문구가 붙는다. 한 바퀴 6초.
 * 사진은 도형으로 그린 가상의 상품 사진이다. 설명용이라 화면 읽기 도구에는 숨긴다.
 */
const LOOP = 6;
const OUT: [number, number] = [5.45, 5.85];
const SHOTS = [0.3, 1.6, 2.9]; // 각 사진이 화면에 들어가는 시각(초)

const CUES: Cue[] = [
  ...SHOTS.flatMap((t, i) => [
    { name: `ppPick${i}`, at: t, dur: 0.25, from: "scale(0.6)" },
    { name: `ppShot${i}`, at: t + 0.1, dur: 1.4, from: "scale(1.18)" },
  ]),
  { name: "ppLine0", at: 4.2, dur: 0.35, from: "translateY(60%)" },
  { name: "ppLine1", at: 4.4, dur: 0.35, from: "translateY(60%)" },
];
const CSS = CUES.map((c) => cueCss(c, LOOP, OUT)).join("");
const p = (name: string) => play(name, LOOP);

/** 가상의 상품 사진 세 장: 배경색과 도형만 다르다. */
const PHOTOS = [
  { bg: "#3b3530", shape: "left-1/2 top-[34%] w-[46%] aspect-square -translate-x-1/2 rounded-full", fill: "#c9a46a" },
  { bg: "#2f3638", shape: "left-1/2 top-[22%] w-[34%] h-[52%] -translate-x-1/2 rounded-t-[999px]", fill: "#8fb0a9" },
  { bg: "#38303a", shape: "left-1/2 top-[30%] w-[52%] h-[38%] -translate-x-1/2 rounded-sm", fill: "#b58aa0" },
];

function Photo({ i, className = "" }: { i: number; className?: string }) {
  const ph = PHOTOS[i];
  return (
    <span className={`absolute inset-0 ${className}`} style={{ background: ph.bg }}>
      <span className="absolute inset-x-0 bottom-0 h-[30%] bg-black/20" />
      <span className={`absolute ${ph.shape}`} style={{ background: ph.fill }} />
    </span>
  );
}

export function PromoStage() {
  return (
    <div aria-hidden="true" className="flex w-full max-w-[440px] items-end justify-center gap-5 select-none md:gap-8">
      <style href="landing-promo" precedence="default">
        {CSS}
      </style>
      <ul className="m-0 grid w-[42%] max-w-[180px] list-none grid-cols-2 gap-2 p-0">
        {PHOTOS.map((_, i) => (
          <li key={i} className="relative aspect-square overflow-hidden rounded-sm border border-line">
            <Photo i={i} />
            <span className="absolute right-1 top-1 grid size-4 place-items-center rounded-full bg-accent text-[10px] font-bold text-[#1b1c1f]" style={p(`ppPick${i}`)}>
              {i + 1}
            </span>
          </li>
        ))}
      </ul>
      <div className="relative aspect-[9/16] w-[38%] max-w-[170px] overflow-hidden rounded-sm border border-line bg-media">
        {PHOTOS.map((_, i) => (
          <span key={i} className="absolute inset-0 origin-[50%_40%]" style={p(`ppShot${i}`)}>
            <Photo i={i} />
          </span>
        ))}
        <span className="absolute inset-x-[10%] bottom-[12%] flex flex-col items-start gap-1">
          <span className="rounded-[2px] bg-accent px-1.5 text-[12px] font-bold leading-[1.5] text-[#1b1c1f]" style={p("ppLine0")}>
            새 메뉴 나왔어요
          </span>
          <span className="text-[11px] font-semibold leading-[1.4] text-white [text-shadow:0_1px_2px_rgba(0,0,0,0.6)]" style={p("ppLine1")}>
            매일 아침 구워요
          </span>
        </span>
        <span className="absolute left-[8%] top-[5%] font-mono text-[9px] text-white/60">0:15</span>
      </div>
    </div>
  );
}
