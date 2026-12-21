"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type CSSProperties } from "react";
import { CATEGORIES, type Category } from "@/components/landing/categories";
import { IntroReplay } from "@/components/landing/IntroPlayer";
import { LoopVideo } from "@/components/landing/LoopVideo";
import { PlannedStage } from "@/components/landing/PlannedStage";
import { ARROW, Icon, WRAP } from "@/components/landing/ui";
import { SERVICE_NAME } from "@/lib/brand";

/** 첫 화면 슬라이드: 지금 만들 수 있는 카테고리(숏폼·마케팅·브이로그·여행일지). 글과 링크는 categories.ts를 그대로 쓴다. */
const SLIDES = CATEGORIES.filter((c) => c.ready);
const pad = (n: number) => String(n).padStart(2, "0");

/** 영상 틀 아래 타임라인 띠의 고른 구간(장식, 시안 B). 슬라이드마다 다른 자리를 비춘다. */
const PICKS = [
  [8, 15],
  [36, 44],
  [52, 57],
  [74, 82],
];

/** 글 층 하나가 바뀔 때: 나가는 층은 빨리(160ms) 사라지고 들어오는 층은 조금 늦게(80ms) 280ms 동안 나타난다. 같은 자리에서 겹쳐 바뀐다. */
const FADE_ON = "visible opacity-100 transition-[opacity,visibility] duration-[280ms] delay-[80ms] ease-[cubic-bezier(0.23,1,0.32,1)]";
const FADE_OFF = "invisible opacity-0 transition-[opacity,visibility] duration-[160ms] ease-[cubic-bezier(0.23,1,0.32,1)]";
/** 겹쳐 쌓는 칸: 모든 층이 같은 칸에 놓여 칸 크기는 가장 큰 층에 맞춰 고정된다(넘겨도 위치가 흔들리지 않는다). */
const STACK = "grid [grid-template-areas:'s'] *:[grid-area:s]";

const ROUND =
  "grid size-11 flex-none place-items-center rounded-full border border-line-strong text-fg transition-[transform,background-color] duration-150 ease-[cubic-bezier(0.23,1,0.32,1)] active:scale-[0.94] [@media(hover:hover)]:hover:bg-raised";

/** 그림 상자 안 내용: 결과물 9:16 카드(최대 셋, 같은 폭) 또는 받게 될 구성 그림. 상자 가운데에 놓는다. */
function Media({ s }: { s: Category }) {
  const clips = s.clips.slice(0, 3);
  if (clips.length === 0) {
    const kind = s.slug === "vlog" ? "vlog" : "travel";
    return (
      <>
        <div className="lg:hidden">
          <PlannedStage kind={kind} size="md" />
        </div>
        <div className="hidden lg:block">
          <PlannedStage kind={kind} size="lg" />
        </div>
      </>
    );
  }
  return clips.map((c, i) => (
    <div
      key={c.name}
      className={`relative w-[27%] flex-none overflow-hidden rounded-xl ${i === 0 ? "outline-2 outline-offset-[3px] outline-accent [outline-style:solid]" : "opacity-90"}`}
    >
      <LoopVideo name={c.name} eager={i === 0} />
    </div>
  ));
}

/**
 * 첫 화면 영상 틀(시안 B): 먹색 바탕 위 둥근 영상 틀. 넓은 화면은 왼쪽 글·오른쪽 그림 상자 두 칸, 좁은 화면은 그림 상자 위·글 아래.
 * 맨 아래 줄은 타임라인(장식)과 이전 · 01~04 · 다음. 틀 안 좌우 여백은 같고, 그림 상자는 모든 슬라이드에서 같은 크기이며 내용은 그 가운데에 놓는다.
 * 글은 네 슬라이드를 한 칸에 겹쳐 두고 지금 것만 보인다(높이가 가장 긴 글에 맞춰 고정돼 제목·버튼 자리가 그대로다). 바뀔 때 같은 자리에서 겹쳐 바뀌고,
 * 그림은 넘기는 방향으로 짧게 밀려 바뀐다. 움직임 줄이기 설정이면 바로 바뀐다. 좌우 화살표 키(틀 안에 초점이 있을 때)와 좌우 밀기로도 넘긴다.
 * 저절로 넘기지 않는다(사람이 누를 때만). 바뀐 슬라이드는 aria-live로 알린다.
 */
export function HeroFrame() {
  const [cur, setCur] = useState(0);
  const [prev, setPrev] = useState<number | null>(null);
  const [dir, setDir] = useState(1);
  const timer = useRef<number | undefined>(undefined);
  const touch = useRef<{ x: number; y: number } | null>(null);

  useEffect(() => () => window.clearTimeout(timer.current), []);

  const show = (next: number, d: number) => {
    if (next === cur) return;
    const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.clearTimeout(timer.current);
    setDir(d);
    setPrev(reduce ? null : cur);
    setCur(next);
    if (!reduce) timer.current = window.setTimeout(() => setPrev(null), 240);
  };
  const go = (d: number) => show((cur + d + SLIDES.length) % SLIDES.length, d);

  const s = SLIDES[cur];
  const layers = prev === null || prev === cur ? [cur] : [prev, cur];

  return (
    <section
      aria-labelledby="hero-title"
      aria-roledescription="carousel"
      className="relative overflow-x-clip bg-[radial-gradient(60%_50%_at_72%_0%,rgb(140_146_160/0.22),transparent_70%),radial-gradient(45%_45%_at_8%_100%,rgb(90_96_110/0.18),transparent_70%)]"
    >
      <h1 id="hero-title" className="sr-only">
        {SERVICE_NAME}(컷픽): 만들 것을 고르면 영상을 다듬고 글도 함께 붙여 드려요
      </h1>
      <p aria-live="polite" className="sr-only">
        {`${cur + 1} / ${SLIDES.length}: ${s.name}. ${s.title.replace("\n", " ")}`}
      </p>
      <div className={`${WRAP} pb-12 pt-6 md:pb-20 md:pt-10`}>
        <div
          aria-roledescription="slide"
          aria-label={`${cur + 1} / ${SLIDES.length}: ${s.name}`}
          onKeyDown={(e) => {
            if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
              e.preventDefault();
              go(e.key === "ArrowLeft" ? -1 : 1);
            }
          }}
          onTouchStart={(e) => {
            const t = e.touches[0];
            touch.current = { x: t.clientX, y: t.clientY };
          }}
          onTouchEnd={(e) => {
            const start = touch.current;
            touch.current = null;
            if (!start) return;
            const t = e.changedTouches[0];
            const dx = t.clientX - start.x;
            if (Math.abs(dx) > 48 && Math.abs(dx) > Math.abs(t.clientY - start.y) * 1.5) go(dx < 0 ? 1 : -1);
          }}
          className="deck flex flex-col gap-7 rounded-3xl border border-white/10 p-5 md:p-10 lg:gap-10 lg:p-14"
        >
          <div className="flex flex-col gap-7 lg:grid lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] lg:gap-14">
            {/* 그림 상자: 모든 슬라이드에서 같은 크기, 내용은 가로·세로 가운데 */}
            <div
              className="relative aspect-[4/3] overflow-hidden rounded-2xl bg-white/[0.03] md:aspect-[16/9] lg:order-2 lg:aspect-auto lg:h-[400px]"
              style={{ "--dir": dir } as CSSProperties}
            >
              {layers.map((i) => (
                <div
                  key={SLIDES[i].slug}
                  aria-hidden={i !== cur || undefined}
                  className={`absolute inset-0 flex items-center justify-center gap-[4%] ${prev === null ? "" : i === cur ? "slide-in" : "slide-out"}`}
                >
                  <Media s={SLIDES[i]} />
                </div>
              ))}
            </div>

            {/* 글: 위는 이름표·제목·설명(네 슬라이드를 겹쳐 둔 칸), 아래는 주 버튼·인트로 다시 보기 */}
            <div className="hero-enter flex flex-col gap-7 lg:order-1 lg:h-[400px]">
              <div className={STACK}>
                {SLIDES.map((x, i) => (
                  <div key={x.slug} aria-hidden={i !== cur || undefined} className={`flex flex-col gap-4 ${i === cur ? FADE_ON : FADE_OFF}`}>
                    <p className="m-0 text-[13px] font-medium text-fg-muted">
                      <span className="font-bold text-fg">{SERVICE_NAME}</span> · {pad(i + 1)} {x.name}
                    </p>
                    <p className="m-0 mt-2 whitespace-pre-line text-[clamp(30px,3vw,46px)] font-bold leading-[1.22] tracking-[-0.04em] text-ink">{x.title}</p>
                    <p className="m-0 max-w-[30em] text-[15px] leading-[1.7] text-fg-muted [text-wrap:pretty]">{x.desc}</p>
                  </div>
                ))}
              </div>
              <div className="flex flex-wrap items-center gap-x-5 gap-y-2 lg:mt-auto">
                <div className={STACK}>
                  {SLIDES.map((x, i) => (
                    <Link
                      key={x.slug}
                      href={x.href ?? `/c/${x.slug}`}
                      inert={i !== cur}
                      aria-hidden={i !== cur || undefined}
                      className={`inline-flex h-12 items-center gap-2 justify-self-start rounded-[10px] bg-accent px-6 text-[15px] font-bold text-accent-ink no-underline [@media(hover:hover)]:hover:bg-accent-hover ${i === cur ? FADE_ON : FADE_OFF} active:scale-[0.97]`}
                    >
                      {x.cta}
                      <Icon d={ARROW} className="hot-nudge" />
                    </Link>
                  ))}
                </div>
                <IntroReplay className="inline-flex h-11 items-center gap-2 text-[14px] font-semibold text-fg-muted transition-colors duration-150 [@media(hover:hover)]:hover:text-fg" />
              </div>
            </div>
          </div>

          {/* 아래 줄: 타임라인(장식), 이전 · 01~04 · 다음 */}
          <div className="flex items-center gap-5">
            <span aria-hidden="true" className="relative hidden h-1.5 flex-1 rounded-full bg-white/10 md:block">
              {PICKS.map(([a, b], i) => (
                <span
                  key={a}
                  className={`absolute inset-y-0 rounded-full transition-colors duration-300 ${i === cur ? "bg-accent" : "bg-white/25"}`}
                  style={{ left: `${a}%`, width: `${b - a}%` }}
                />
              ))}
              <span
                className="absolute -top-1.5 h-[18px] w-0.5 bg-fg transition-[left] duration-300 ease-[cubic-bezier(0.23,1,0.32,1)]"
                style={{ left: `${PICKS[cur][0] + 3}%` }}
              />
            </span>
            <div className="flex flex-1 items-center justify-between gap-2 md:flex-none md:justify-start">
              <button type="button" onClick={() => go(-1)} className={ROUND} aria-label="이전 슬라이드">
                <Icon d={ARROW} className="rotate-180" />
              </button>
              <ul className="m-0 flex list-none items-center gap-1 p-0" aria-label="슬라이드 고르기">
                {SLIDES.map((x, i) => (
                  <li key={x.slug}>
                    <button
                      type="button"
                      onClick={() => show(i, i > cur ? 1 : -1)}
                      aria-current={i === cur ? "true" : undefined}
                      aria-label={`${i + 1}번 슬라이드: ${x.name}`}
                      className={`grid h-11 min-w-9 place-items-center font-mono text-[14px] font-semibold tabular-nums transition-colors duration-150 ${i === cur ? "text-fg" : "text-fg-subtle [@media(hover:hover)]:hover:text-fg-muted"}`}
                    >
                      <span className={`border-b-2 pb-0.5 transition-colors duration-200 ${i === cur ? "border-accent" : "border-transparent"}`}>{pad(i + 1)}</span>
                    </button>
                  </li>
                ))}
              </ul>
              <button type="button" onClick={() => go(1)} className={ROUND} aria-label="다음 슬라이드">
                <Icon d={ARROW} />
              </button>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
