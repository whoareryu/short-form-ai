import { cueCss, play, type Cue } from "@/components/landing/cue";

/**
 * 소개 화면 첫 그림: 16:9 원본 → 재생 헤드가 타임라인을 훑으며 구간을 고르고 → 다른 얼굴은 흐리게 →
 * 주인공 둘레로 9:16 화면을 다시 잡고 → 자막이 한 단어씩 → 숏폼 카드가 쌓인다. 한 바퀴 6초.
 * 사람은 도형으로만 그린다. 설명용 그림이라 화면 읽기 도구에는 숨기고 옆 문장이 뜻을 전한다.
 */
const LOOP = 6;
const OUT: [number, number] = [5.45, 5.85];

// 재생 헤드: 0.25초에 출발해 2.35초 동안 일정한 속도로 끝까지 간다. 구간 채우기를 헤드와 맞추려고 linear로 간다.
const HEAD_AT = 0.25;
const HEAD_DUR = 2.35;
const at = (p: number) => HEAD_AT + HEAD_DUR * p;

/** 타임라인에서 고른 구간(0~1 위치). 셋이 각각 숏폼 하나가 된다. */
const PICKS = [
  [0.1, 0.24],
  [0.4, 0.53],
  [0.7, 0.86],
] as const;

// 9:16 다시 잡기: 16:9 화면 높이를 그대로 두면 폭은 (9/16)/(16/9) = 31.64%다. 주인공(가로 58%)을 가운데에 둔다.
const CROP_W = 31.64;
const CROP_L = 58 - CROP_W / 2;

const CUES: Cue[] = [
  ...PICKS.flatMap(([a, b], i) => [
    { name: `lpFill${i}`, at: at(a), dur: at(b) - at(a), from: "scaleX(0)", fade: false, ease: "linear" },
    { name: `lpCutA${i}`, at: at(a), dur: 0.22, from: "scaleY(0.2)" },
    { name: `lpCutB${i}`, at: at(b), dur: 0.22, from: "scaleY(0.2)" },
  ]),
  { name: "lpDetect", at: 1.0, dur: 0.25, from: "scale(1.15)" },
  { name: "lpBlur", at: 1.45, dur: 0.4, from: "none" },
  { name: "lpDim", at: 2.75, dur: 0.45, from: "none" },
  { name: "lpCrop", at: 2.75, dur: 0.45, from: "scale(1.06)" },
  { name: "lpWord0", at: 3.3, dur: 0.3, from: "translateY(40%) scale(0.96)" },
  { name: "lpWord1", at: 3.55, dur: 0.3, from: "translateY(40%) scale(0.96)" },
  { name: "lpWord2", at: 3.8, dur: 0.3, from: "translateY(40%) scale(0.96)" },
  { name: "lpCard0", at: 4.05, dur: 0.5, from: "translate(-70%, 8%) scale(0.9)" },
  { name: "lpCard1", at: 4.3, dur: 0.5, from: "translate(-70%, 8%) scale(0.9)" },
  { name: "lpCard2", at: 4.55, dur: 0.5, from: "translate(-70%, 8%) scale(0.9)" },
];

// 재생 헤드는 나타났다가 끝까지 훑고 오른쪽 끝에 멈춘 채로 있다가 함께 사라진다. 원래 자리는 오른쪽 끝(정지 화면).
const HEAD_CSS =
  `@keyframes lpHead{` +
  `0%{opacity:0;transform:translateX(0)}` +
  `${((HEAD_AT / LOOP) * 100).toFixed(2)}%{opacity:1;transform:translateX(0);animation-timing-function:linear}` +
  `${(((HEAD_AT + HEAD_DUR) / LOOP) * 100).toFixed(2)}%,${((OUT[0] / LOOP) * 100).toFixed(2)}%{opacity:1;transform:translateX(100%)}` +
  `${((OUT[1] / LOOP) * 100).toFixed(2)}%,100%{opacity:0;transform:translateX(100%)}}`;

const CSS = HEAD_CSS + CUES.map((c) => cueCss(c, LOOP, OUT)).join("");
const p = (name: string) => play(name, LOOP);

const WORDS = ["여기가", "제일", "재밌어요"];
const TICKS = ["00:00", "02:30", "05:00", "07:30", "10:00"];

/** 도형으로 그린 사람: 머리(원)와 어깨(위가 둥근 사각형). x는 가로 중심(%), size는 머리 폭(%). */
function Figure({ x, size, head, body, top }: { x: number; size: number; head: string; body: string; top: number }) {
  return (
    <>
      <span className="absolute aspect-square rounded-full" style={{ left: `${x - size / 2}%`, top: `${top}%`, width: `${size}%`, background: head }} />
      <span
        className="absolute bottom-0 rounded-t-[999px]"
        style={{ left: `${x - size * 1.15}%`, top: `${top + size * 1.75}%`, width: `${size * 2.3}%`, background: body }}
      />
    </>
  );
}

/** 결과 숏폼 카드 한 장: 9:16 안에 주인공 도형과 코발트 자막 띠. */
function ShortCard({ n, time }: { n: number; time: string }) {
  return (
    <span className="relative block aspect-[9/16] w-full overflow-hidden rounded-sm border border-white/15 bg-media shadow-[0_10px_24px_rgba(0,0,0,0.35)]">
      <span className="absolute inset-x-0 bottom-0 h-[38%] bg-white/[0.04]" />
      <span className="absolute left-1/2 top-[30%] aspect-square w-[34%] -translate-x-1/2 rounded-full bg-[#7d838d]" />
      <span className="absolute bottom-0 left-1/2 top-[52%] w-[78%] -translate-x-1/2 rounded-t-[999px] bg-[#4f555e]" />
      <span className="absolute inset-x-[16%] bottom-[14%] h-[5%] rounded-[1px] bg-accent" />
      <span className="absolute left-[8%] top-[5%] font-mono text-[9px] text-white/70 md:text-[10px]">{String(n).padStart(2, "0")}</span>
      <span className="absolute right-[8%] top-[5%] font-mono text-[8px] text-white/50 md:text-[9px]">{time}</span>
    </span>
  );
}

export function IntroStage() {
  return (
    <div aria-hidden="true" className="flex w-full flex-col gap-3 select-none">
      <style href="landing-intro" precedence="default">
        {CSS}
      </style>

      <div className="grid grid-cols-[minmax(0,1fr)_22%] items-end gap-3 md:gap-5">
        {/* 원본 모니터(16:9). 편집기 모니터처럼 늘 검다 */}
        <div className="@container relative aspect-video overflow-hidden rounded-sm border border-line bg-media">
          <span className="absolute inset-x-0 bottom-0 h-[36%] bg-white/[0.04]" />
          <span className="absolute left-[8%] top-[18%] h-[30%] w-[14%] rounded-sm bg-white/[0.03]" />
          <Figure x={22} size={8} top={30} head="#5c616a" body="#383c43" />
          <Figure x={58} size={10} top={24} head="#7d838d" body="#4f555e" />

          {/* 다른 사람 얼굴: 찾고(점선 상자) 흐리게 */}
          <span className="absolute aspect-square rounded-full bg-[#8a9099] blur-[3px] [background-image:repeating-linear-gradient(90deg,#6b717b_0_25%,#a1a7b0_25%_50%)]" style={{ left: "17.5%", top: "29%", width: "9%", ...p("lpBlur") }} />
          <span className="absolute aspect-square rounded-[2px] border border-dashed border-white/70" style={{ left: "16%", top: "26.5%", width: "12%", ...p("lpDetect") }} />

          {/* 9:16 다시 잡기: 바깥은 어둡게, 안은 코발트 테두리 */}
          <span className="absolute inset-y-0 left-0 bg-black/65" style={{ width: `${CROP_L}%`, ...p("lpDim") }} />
          <span className="absolute inset-y-0 right-0 bg-black/65" style={{ width: `${100 - CROP_L - CROP_W}%`, ...p("lpDim") }} />
          <span className="absolute inset-y-0 border-2 border-accent" style={{ left: `${CROP_L}%`, width: `${CROP_W}%`, ...p("lpCrop") }}>
            <span className="absolute left-1 top-1 rounded-[2px] bg-accent px-1 font-mono text-[max(9px,2.2cqw)] font-semibold leading-[1.4] text-accent-ink">9:16</span>
          </span>

          {/* 자막: 한 단어씩 올라온다. 마지막 단어는 강조 */}
          <span className="absolute bottom-[11%] flex justify-center gap-[0.8cqw] font-bold" style={{ left: `${CROP_L}%`, width: `${CROP_W}%` }}>
            {WORDS.map((w, i) => (
              <span
                key={w}
                className={`inline-block rounded-[2px] px-[0.5cqw] text-[max(10px,2.9cqw)] leading-[1.3] ${i === WORDS.length - 1 ? "bg-accent text-accent-ink" : "text-white [text-shadow:0_1px_2px_rgba(0,0,0,0.6)]"}`}
                style={p(`lpWord${i}`)}
              >
                {w}
              </span>
            ))}
          </span>

          <span className="absolute left-[3%] top-[5%] font-mono text-[max(9px,2cqw)] text-white/55">원본 16:9</span>
        </div>

        {/* 숏폼 카드 더미: 다시 잡은 화면이 왼쪽에서 날아와 쌓인다 */}
        <div className="relative aspect-[9/16] w-full">
          {[
            { r: "-rotate-6 -translate-x-[14%] translate-y-[2%]", t: "00:58" },
            { r: "rotate-3 translate-x-[6%] -translate-y-[3%]", t: "00:41" },
            { r: "rotate-0", t: "00:52" },
          ].map((c, i) => (
            <span key={i} className={`absolute inset-0 ${c.r}`}>
              <span className="block" style={p(`lpCard${i}`)}>
                <ShortCard n={i + 1} time={c.t} />
              </span>
            </span>
          ))}
        </div>
      </div>

      {/* 타임라인: 재생 헤드가 훑으며 고른 구간에 컷 표시를 찍는다 */}
      <div className="flex flex-col gap-1.5">
        <div className="relative h-8 overflow-visible rounded-[2px] bg-sunken bg-[repeating-linear-gradient(90deg,transparent_0_15px,var(--color-line)_15px_16px)] md:h-9">
          {PICKS.map(([a, b], i) => (
            <span key={a} className="absolute inset-y-0" style={{ left: `${a * 100}%`, width: `${(b - a) * 100}%` }}>
              <span className="absolute inset-0 origin-left bg-accent-soft" style={p(`lpFill${i}`)} />
              <span className="absolute inset-y-0 left-0 w-0.5 bg-accent-text" style={p(`lpCutA${i}`)} />
              <span className="absolute inset-y-0 right-0 w-0.5 bg-accent-text" style={p(`lpCutB${i}`)} />
            </span>
          ))}
          <span className="pointer-events-none absolute inset-0" style={{ transform: "translateX(100%)", ...p("lpHead") }}>
            <span className="absolute -bottom-1 -top-1.5 left-0 w-0.5 -translate-x-1/2 bg-brand-text" />
            <span className="absolute -top-2.5 left-0 size-2.5 -translate-x-1/2 rotate-45 bg-brand-text" />
          </span>
        </div>
        <div className="flex justify-between font-mono text-[11px] tabular-nums text-fg-subtle">
          {TICKS.map((t) => (
            <span key={t}>{t}</span>
          ))}
        </div>
      </div>
    </div>
  );
}
