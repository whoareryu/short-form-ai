"use client";

import { useEffect, useRef, useState, type CSSProperties } from "react";
import { IntroReplay } from "@/components/landing/IntroPlayer";
import { Tilt } from "@/components/landing/Tilt";
import { HERO, type Clip } from "@/components/landing/media";

// 모니터 아래 재생 조작 단추(아이콘 + 글자). 터치 대상 44px.
const CONTROL =
  "inline-flex h-11 items-center gap-2 rounded-[10px] border border-line-strong bg-white/[0.03] px-3.5 text-[13px] font-semibold text-fg transition-[transform,background-color] duration-150 ease-[cubic-bezier(0.23,1,0.32,1)] active:scale-[0.97] [@media(hover:hover)]:hover:bg-raised";

/**
 * 첫 화면 오른쪽: 어두운 스튜디오 창(2026-12-17 지시서). 창 막대(창 단추 점, 제목) 아래에
 * 미디어 빈(만든 숏폼 다섯) · 9:16 프로그램 모니터(고른 숏폼 미리보기, 비율·자막 표시, 재생 조작) · 타임라인(10분 원본 위 V1 구간 블록과 A1 파형).
 * 고른 숏폼의 구간은 강조색 블록과 인/아웃 꺾쇠로 표시하고, 흰 재생 헤드가 미리보기 재생에 맞춰 그 구간 안을 지나간다(이 화면에서 움직이는 재생 헤드는 이것 하나).
 * 구간 위치는 "긴 원본에서 볼 만한 구간을 고른다"는 설명용 그림이다(카드들의 실제 원본은 여럿이다).
 * 미디어 빈을 누르면 그 숏폼으로 바뀐다. 움직임 줄이기 설정이면 영상을 틀지 않고 포스터와 구간 시작에 선 재생 헤드를 보인다.
 * 반복 재생이라 멈춤 단추를 둔다(누르면 저절로 다시 틀지 않는다. 움직임 줄이기 설정에서도 재생을 누르면 튼다).
 * 3D(2026-12-17 지시서): 창 전체가 비스듬히(rotateX 4deg, rotateY -8deg) 떠 있고 히어로 섹션 위 마우스를 따라 돈다(Tilt hero).
 * 안쪽은 translateZ로 층을 나눈다: 미디어 빈·타임라인(--depth-1) < 재생 조작·제목(--depth-2) < 9:16 모니터(--depth-3, 파란 빛 테두리).
 * 재생하는 동안 A1 파형이 박자처럼 오르내리고, 재생한 만큼 파형에 옅은 파랑이 차며, 제목 아래 자막 진행 막대가 찬다.
 */
const SOURCE = 600; // 10분 원본
const FPS = 30;
const TICKS = [0, 150, 300, 450, 600];
// 숏폼마다 원본에서 가져온 구간의 시작(초). 끝은 시작 + 숏폼 길이.
const STARTS = [42, 148, 262, 371, 498];

const secOf = (len: string) => {
  const [m, s] = len.split(":").map(Number);
  return m * 60 + s;
};
const RANGES = HERO.map((c, i) => ({ start: STARTS[i], end: STARTS[i] + secOf(c.length) }));
const pct = (t: number) => `${((t / SOURCE) * 100).toFixed(3)}%`;
// 구간 블록 폭. 짧은 구간도 번호가 인/아웃 꺾쇠 사이에 보이게 최소 22px로 둔다(꺾쇠·재생 헤드도 같은 폭을 쓴다).
const span = (r: { start: number; end: number }) => `max(${pct(r.end - r.start)}, 22px)`;
const pad = (n: number) => String(n).padStart(2, "0");
/** 초 → 편집기 타임코드 HH:MM:SS:FF(30fps). */
function tc(t: number): string {
  const f = Math.floor((t % 1) * FPS);
  const s = Math.floor(t);
  return `${pad(Math.floor(s / 3600))}:${pad(Math.floor(s / 60) % 60)}:${pad(s % 60)}:${pad(f)}`;
}
const mmss = (t: number) => `${pad(Math.floor(t / 60))}:${pad(t % 60)}`;

// A1 파형: 원본 전체에 걸친 막대 120개. 서버·브라우저가 같은 값을 그리도록 정해진 식으로 만든다.
const BARS = Array.from({ length: 120 }, (_, i) => {
  const v = 0.35 + 0.3 * Math.sin(i * 0.9) * Math.sin(i * 0.23) + 0.25 * Math.sin(i * 2.7 + 1);
  return +Math.min(0.95, Math.max(0.12, Math.abs(v))).toFixed(3);
});

export function HeroDeck() {
  const [cur, setCur] = useState(0);
  const video = useRef<HTMLVideoElement>(null);
  const head = useRef<HTMLSpanElement>(null);
  const time = useRef<HTMLSpanElement>(null);
  const fill = useRef<HTMLSpanElement>(null);
  const cap = useRef<HTMLSpanElement>(null);
  // auto: 보일 때 저절로 재생(움직임 줄이기면 멈춤), stop·play: 사람이 고른 상태
  const [mode, setMode] = useState<"auto" | "stop" | "play">("auto");
  const [playing, setPlaying] = useState(false);
  const clip = HERO[cur];
  const range = RANGES[cur];

  // 보일 때만 재생하고, 재생하는 동안 프레임마다 재생 헤드와 타임코드를 옮긴다(React 다시 그리기 없이 transform·글자만).
  useEffect(() => {
    const v = video.current;
    if (!v) return;
    setPlaying(!v.paused); // 클립을 바꾸면 <video>가 새로 붙는다: 이전 영상의 재생 상태를 남기지 않는다
    const reduce = matchMedia("(prefers-reduced-motion: reduce)");
    let visible = false;
    let raf = 0;
    const draw = () => {
      const p = v.duration ? v.currentTime / v.duration : 0;
      if (head.current) head.current.style.transform = `translateX(${(p * 100).toFixed(2)}%)`;
      if (fill.current) fill.current.style.transform = `scaleX(${p.toFixed(4)})`;
      if (cap.current) cap.current.style.transform = `scaleX(${p.toFixed(4)})`;
      if (time.current) time.current.textContent = tc(range.start + p * (range.end - range.start));
    };
    const loop = () => {
      draw();
      raf = requestAnimationFrame(loop);
    };
    const onPlay = () => {
      setPlaying(true);
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(loop);
    };
    const onPause = () => {
      setPlaying(false);
      cancelAnimationFrame(raf);
    };
    const sync = () => {
      if (visible && (mode === "play" || (mode === "auto" && !reduce.matches))) v.play().catch(() => {});
      else v.pause();
    };
    const io = new IntersectionObserver(
      ([e]) => {
        visible = e.isIntersecting;
        sync();
      },
      { threshold: 0.2 },
    );
    draw();
    v.addEventListener("play", onPlay);
    v.addEventListener("pause", onPause);
    reduce.addEventListener("change", sync);
    io.observe(v);
    return () => {
      cancelAnimationFrame(raf);
      io.disconnect();
      v.removeEventListener("play", onPlay);
      v.removeEventListener("pause", onPause);
      reduce.removeEventListener("change", sync);
    };
  }, [cur, mode, range.start, range.end]);

  return (
    <div role="group" aria-label="편집 화면 예시: 긴 원본에서 고른 구간이 숏폼이 돼요" className="hero-deck">
      <Tilt
        kind="hero"
        area="section"
        scroll
        className="rounded-2xl"
        bodyClassName="deck flex select-none flex-col border border-white/10 shadow-[0_1px_2px_rgb(15_23_42/0.08),0_32px_64px_-32px_rgb(15_23_42/0.45),inset_0_1px_0_rgb(255_255_255/0.08)]"
      >
      {/* 창 막대: 창 단추 점(장식), 제목, 지금 고른 숏폼 번호 */}
      <div className="grid h-11 grid-cols-[1fr_auto_1fr] items-center gap-3 rounded-t-2xl border-b border-line bg-sunken px-4">
        <span aria-hidden="true" className="flex gap-1.5">
          <span className="size-2.5 rounded-full bg-white/20" />
          <span className="size-2.5 rounded-full bg-white/20" />
          <span className="size-2.5 rounded-full bg-white/20" />
        </span>
        <span className="text-[13px] font-semibold text-fg-muted">미리보기</span>
        <span aria-hidden="true" className="text-right font-mono text-[12px] tabular-nums text-fg-subtle">
          {pad(cur + 1)} / {pad(HERO.length)}
        </span>
      </div>

      <div className="p3d grid md:grid-cols-[minmax(0,13rem)_minmax(0,1fr)]">
        {/* 미디어 빈: 좁은 화면에서는 모니터 아래 썸네일 한 줄 */}
        <div className="z-d1 order-2 flex flex-col gap-2 border-t border-line p-3 md:order-none md:border-r md:border-t-0">
          <span aria-hidden="true" className="hidden items-baseline justify-between px-1.5 pb-1 pt-0.5 text-[12px] md:flex">
            <span className="font-semibold text-fg-muted">미디어 빈</span>
            <span className="font-mono tabular-nums text-fg-subtle">{pad(HERO.length)}</span>
          </span>
          <ul className="m-0 flex list-none justify-center gap-2 p-0 md:flex-col md:gap-1">
            {HERO.map((c, i) => (
              <li key={c.name}>
                <BinItem clip={c} n={i + 1} on={i === cur} onPick={() => setCur(i)} />
              </li>
            ))}
          </ul>
        </div>

        {/* 프로그램 모니터 */}
        <div className="p3d flex flex-col items-center gap-3 bg-sunken/60 px-4 pb-4 pt-3">
          <div aria-hidden="true" className="z-d1 flex w-full items-center justify-between text-[12px]">
            <span className="font-semibold text-fg-muted">프로그램</span>
            <span className="flex items-center gap-1.5">
              <span className="rounded-md border border-line-strong px-1.5 py-0.5 font-mono leading-none tabular-nums text-fg-muted">9:16</span>
              <span className="rounded-md border border-line-strong px-1.5 py-0.5 leading-none text-fg-muted">자막</span>
            </span>
          </div>
          {/* 9:16 모니터: 가장 앞 층. 파란 빛 테두리와 아래 번짐으로 판에서 떠 보인다. */}
          <div className="z-d3 relative aspect-[9/16] w-[min(60%,15rem)] overflow-hidden rounded-xl bg-media shadow-[0_0_0_1px_rgb(96_165_250/0.35),0_18px_40px_-12px_rgb(37_99_235/0.55),0_30px_60px_-20px_rgb(0_0_0/0.6)]">
            <video
              key={clip.name}
              ref={video}
              aria-hidden="true"
              tabIndex={-1}
              muted
              loop
              playsInline
              preload="auto"
              poster={`/landing/${clip.name}.jpg`}
              width={540}
              height={960}
              className="screen-in absolute inset-0 size-full object-cover"
            >
              <source src={`/landing/${clip.name}.webm`} type="video/webm" />
              <source src={`/landing/${clip.name}.mp4`} type="video/mp4" />
            </video>
            <span className="pointer-events-none absolute left-2 top-2 rounded-md bg-cobalt px-1.5 py-1 text-[11px] font-bold leading-none text-white">
              숏폼
            </span>
            <span className="pointer-events-none absolute bottom-2 right-2 rounded-md bg-black/60 px-1.5 py-1 font-mono text-[11px] leading-none tabular-nums text-white backdrop-blur-sm">
              {clip.length}
            </span>
          </div>
          {/* 제목(자막처럼 단어가 차례로 올라온다)과 그 아래 자막 진행 막대 */}
          <div className="z-d2 flex max-w-full flex-col items-center gap-1.5">
            <p key={clip.name} className="m-0 max-w-full truncate text-[14px] font-semibold text-fg">
              {clip.title.split(" ").map((w, i, all) => (
                <span key={i} className="cap-word" style={{ "--i": i } as CSSProperties}>
                  {w}
                  {i < all.length - 1 && "\u00a0"}
                </span>
              ))}
            </p>
            <span aria-hidden="true" className="block h-0.5 w-24 overflow-hidden rounded-full bg-white/10">
              <span ref={cap} className="block h-full w-full origin-left rounded-full bg-accent-text" style={{ transform: "scaleX(0)" }} />
            </span>
          </div>
          {/* 재생 조작: 재생·일시정지, 지금 타임코드, 인트로 다시 보기 */}
          <div className="z-d2 flex w-full items-center justify-between gap-2">
            <button type="button" onClick={() => setMode(playing ? "stop" : "play")} className={CONTROL}>
              <svg aria-hidden="true" viewBox="0 0 16 16" className="size-4 fill-current">
                {playing ? (
                  <path d="M4 2.5h2.6v11H4zM9.4 2.5H12v11H9.4z" />
                ) : (
                  <path d="M4.5 2.6v10.8a.6.6 0 0 0 .9.5l8.4-5.4a.6.6 0 0 0 0-1L5.4 2.1a.6.6 0 0 0-.9.5Z" />
                )}
              </svg>
              {playing ? "일시정지" : "재생"}
            </button>
            <span ref={time} aria-hidden="true" className="hidden font-mono text-[12px] tabular-nums text-fg-muted min-[480px]:inline">
              {tc(range.start)}
            </span>
            <IntroReplay className={CONTROL} />
          </div>
        </div>
      </div>

      {/* 타임라인 */}
      <div aria-hidden="true" data-playing={playing || undefined} className="p3d flex flex-col gap-2 rounded-b-2xl border-t border-line px-3 pb-4 pt-3 md:px-4">
        <div className="flex items-center justify-between text-[12px]">
          <span className="font-semibold text-fg-muted">타임라인</span>
          <span className="font-mono tabular-nums text-fg-subtle">원본 10:00</span>
        </div>
        <div className="z-d1 grid grid-cols-[1.75rem_minmax(0,1fr)] gap-x-2">
          <div className="flex flex-col gap-1 pt-[18px] font-mono text-[11px] font-semibold text-fg-subtle">
            <span className="flex h-9 items-center">V1</span>
            <span className="flex h-7 items-center">A1</span>
          </div>
          <div className="relative flex flex-col gap-1">
            {/* 눈금자 */}
            <div className="relative h-[14px] font-mono text-[11px] leading-none tabular-nums text-fg-subtle">
              {TICKS.map((t, i) => (
                <span
                  key={t}
                  className={`absolute top-0 ${i === 0 ? "" : i === TICKS.length - 1 ? "-translate-x-full" : "-translate-x-1/2"}`}
                  style={{ left: pct(t) }}
                >
                  {mmss(t)}
                </span>
              ))}
            </div>
            {/* V1: 원본 전체 띠 위에 고른 구간 블록. 지금 고른 구간만 강조색이다. */}
            <div className="relative h-9 rounded-md bg-white/[0.04] bg-[repeating-linear-gradient(90deg,transparent_0_23px,rgb(255_255_255/0.05)_23px_24px)]">
              {RANGES.map((r, i) => (
                <span
                  key={r.start}
                  className={`absolute inset-y-0 rounded-[3px] transition-colors duration-200 ${i === cur ? "bg-accent" : "bg-white/[0.16]"}`}
                  style={{ left: pct(r.start), width: span(r) }}
                >
                  <span className="absolute left-1/2 top-1 -translate-x-1/2 font-mono text-[10px] leading-none text-white/90">{i + 1}</span>
                </span>
              ))}
              {/* 인/아웃 표시: 고른 구간 양 끝의 꺾쇠 */}
              <span className="pointer-events-none absolute -inset-y-1" style={{ left: pct(range.start), width: span(range) }}>
                <span className="absolute inset-y-0 left-0 w-1.5 border-y-2 border-l-2 border-white" />
                <span className="absolute inset-y-0 right-0 w-1.5 border-y-2 border-r-2 border-white" />
              </span>
            </div>
            {/* A1: 파형 */}
            <svg viewBox="0 0 120 28" preserveAspectRatio="none" className="block h-7 w-full rounded-md bg-white/[0.03]">
              {BARS.map((h, i) => {
                const t = ((i + 0.5) / BARS.length) * SOURCE;
                const inside = t >= range.start - 2.5 && t <= range.end + 2.5;
                return (
                  <rect
                    key={i}
                    x={i + 0.2}
                    width={0.6}
                    y={14 - h * 12}
                    height={h * 24}
                    className={inside ? "wave-live fill-fg-muted" : "fill-white/15"}
                    style={inside ? ({ "--i": i } as CSSProperties) : undefined}
                  />
                );
              })}
            </svg>
            {/* 재생 헤드(흰색): 고른 구간 안을 미리보기 재생에 맞춰 지나간다 */}
            <span className="pointer-events-none absolute inset-y-0" style={{ left: pct(range.start), width: span(range) }}>
              {/* 재생한 만큼 A1에 옅은 파랑이 찬다 */}
              <span ref={fill} className="absolute bottom-0 left-0 h-7 w-full origin-left rounded-[3px] bg-accent-text/25" style={{ transform: "scaleX(0)" }} />
              <span ref={head} className="absolute inset-0 block">
                <span className="absolute -bottom-0.5 top-[16px] left-0 w-0.5 -translate-x-1/2 bg-white" />
                <span className="absolute left-0 top-[11px] size-2.5 -translate-x-1/2 rotate-45 rounded-[2px] bg-white" />
              </span>
            </span>
          </div>
        </div>
      </div>
      </Tilt>
    </div>
  );
}

/** 미디어 빈 한 칸. 넓은 화면은 썸네일 + 제목 + 길이 한 줄, 좁은 화면은 썸네일만(이름은 aria-label). */
function BinItem({ clip, n, on, onPick }: { clip: Clip; n: number; on: boolean; onPick: () => void }) {
  return (
    <button
      type="button"
      aria-pressed={on}
      aria-label={`숏폼 ${n} 보기: ${clip.title}`}
      onClick={onPick}
      className={`flex items-center gap-2.5 rounded-[10px] border p-1 text-left transition-[background-color,border-color] duration-150 ease-[cubic-bezier(0.23,1,0.32,1)] md:w-full md:p-1.5 ${on ? "border-accent-text/60 bg-accent-soft" : "border-transparent [@media(hover:hover)]:hover:bg-raised"}`}
    >
      <img
        src={`/landing/${clip.name}.jpg`}
        alt=""
        width={540}
        height={960}
        className={`block aspect-[9/16] w-11 flex-none rounded-md bg-media object-cover transition-[transform,opacity] duration-300 ease-[var(--ease-pop)] md:w-8 ${on ? "scale-110" : "opacity-80"}`}
      />
      <span className="hidden min-w-0 flex-1 flex-col gap-0.5 md:flex">
        <span className="truncate text-[13px] font-semibold leading-[1.35] text-fg">{clip.title}</span>
        <span className="font-mono text-[11px] tabular-nums text-fg-subtle">
          {pad(n)} · {clip.length}
        </span>
      </span>
    </button>
  );
}
