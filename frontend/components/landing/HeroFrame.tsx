"use client";

import Link from "next/link";
import { useState } from "react";
import { CATEGORIES } from "@/components/landing/categories";
import { IntroReplay } from "@/components/landing/IntroPlayer";
import { LoopVideo } from "@/components/landing/LoopVideo";
import { PlannedStage } from "@/components/landing/PlannedStage";
import { ARROW, Icon } from "@/components/landing/ui";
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

/**
 * 첫 화면 영상 틀(시안 B): 먹색 바탕 위 둥근 영상 틀, 왼쪽 아래 큰 문장과 주 버튼, 오른쪽 9:16 결과물, 좌우 이전/다음, 01 02 03.
 * 저절로 넘기지 않는다(사람이 누를 때만). 바뀐 슬라이드는 aria-live로 알린다.
 */
export function HeroFrame() {
  const [cur, setCur] = useState(0);
  const go = (d: number) => setCur((i) => (i + d + SLIDES.length) % SLIDES.length);
  const s = SLIDES[cur];
  const clips = s.clips.slice(0, 3);

  const nav = "h-11 items-center gap-2 px-2 text-[15px] font-semibold text-fg-muted transition-colors duration-150 [@media(hover:hover)]:hover:text-fg";

  return (
    <section
      aria-labelledby="hero-title"
      aria-roledescription="carousel"
      className="relative overflow-x-clip bg-[radial-gradient(60%_50%_at_72%_0%,rgb(140_146_160/0.22),transparent_70%),radial-gradient(45%_45%_at_8%_100%,rgb(90_96_110/0.18),transparent_70%)]"
    >
      <h1 id="hero-title" className="sr-only">
        {SERVICE_NAME}(컷픽): 만들 것을 고르면 영상을 다듬고 글도 함께 붙여 드려요
      </h1>
      <div className="mx-auto flex w-full max-w-[1360px] items-center gap-2 px-5 pb-1 pt-6 md:px-10 md:pt-10 xl:gap-6 xl:pb-20">
        <button type="button" onClick={() => go(-1)} className={`${nav} hidden flex-none xl:flex`} aria-label="이전 슬라이드">
          <Icon d={ARROW} className="rotate-180" />
          이전
        </button>

        <div
          aria-roledescription="slide"
          aria-label={`${cur + 1} / ${SLIDES.length}: ${s.name}`}
          className="deck relative isolate flex min-w-0 flex-1 flex-col overflow-hidden rounded-3xl border border-white/10 lg:min-h-[560px]"
        >
          {/* 오른쪽 결과물: 넓은 화면은 틀 오른쪽 위, 좁은 화면은 위쪽 줄 */}
          <div key={`m-${s.slug}`} className="screen-in order-1 flex gap-3 overflow-hidden px-5 pt-5 lg:absolute lg:inset-y-0 lg:right-0 lg:w-[50%] lg:items-start lg:gap-4 lg:px-0 lg:pt-12">
            {clips.length > 0 ? (
              clips.map((c, i) => (
                <div
                  key={c.name}
                  className={`relative w-[38%] flex-none overflow-hidden rounded-xl md:w-[30%] lg:w-[min(14rem,34%)] ${i === 0 ? "outline-2 outline-offset-[3px] outline-accent [outline-style:solid]" : "opacity-90"}`}
                >
                  <LoopVideo name={c.name} eager={i === 0} />
                </div>
              ))
            ) : (
              <div className="grid h-[260px] w-full place-items-center rounded-xl bg-white/[0.03] lg:h-[420px] lg:w-[90%]">
                <PlannedStage kind={s.slug === "vlog" ? "vlog" : "travel"} size="md" />
              </div>
            )}
          </div>

          <div className="relative order-2 mt-auto flex flex-col gap-6 px-5 pb-6 pt-7 md:px-10 lg:px-[4.5rem] lg:pb-16">
            <p className="m-0 text-[13px] font-medium text-fg-muted">
              <span className="font-bold text-fg">{SERVICE_NAME}</span> · {pad(cur + 1)} {s.name}
            </p>
            <div aria-live="polite" key={`t-${s.slug}`} className="hero-enter flex flex-col gap-4 lg:max-w-[46%]">
              <p className="m-0 whitespace-pre-line text-[clamp(30px,3vw,46px)] font-bold leading-[1.22] tracking-[-0.04em] text-ink">{s.title}</p>
              <p className="m-0 max-w-[30em] text-[15px] leading-[1.7] text-fg-muted [text-wrap:pretty] lg:max-w-[26em]">{s.desc}</p>
            </div>
            <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
              <Link
                href={s.href ?? `/c/${s.slug}`}
                className="inline-flex h-12 items-center gap-2 rounded-[10px] bg-accent px-6 text-[15px] font-bold text-accent-ink no-underline transition-[transform,background-color] duration-150 active:scale-[0.97] [@media(hover:hover)]:hover:bg-accent-hover"
              >
                {s.cta}
                <Icon d={ARROW} className="hot-nudge" />
              </Link>
              <IntroReplay className="inline-flex h-11 items-center gap-2 text-[14px] font-semibold text-fg-muted transition-colors duration-150 [@media(hover:hover)]:hover:text-fg" />
            </div>

            {/* 아래 띠: 타임라인(장식)과 01 02 03 */}
            <div className="flex items-center gap-5 pt-2">
              <span aria-hidden="true" className="relative h-1.5 flex-1 rounded-full bg-white/10">
                {PICKS.map(([a, b], i) => (
                  <span
                    key={a}
                    className={`absolute inset-y-0 rounded-full transition-colors duration-300 ${i === cur ? "bg-accent" : "bg-white/25"}`}
                    style={{ left: `${a}%`, width: `${b - a}%` }}
                  />
                ))}
                <span className="absolute -top-1.5 h-[18px] w-0.5 bg-fg transition-[left] duration-500" style={{ left: `${PICKS[cur][0] + 3}%` }} />
              </span>
              <ul className="m-0 flex list-none items-center gap-1 p-0" aria-label="슬라이드 고르기">
                {SLIDES.map((x, i) => (
                  <li key={x.slug}>
                    <button
                      type="button"
                      onClick={() => setCur(i)}
                      aria-current={i === cur ? "true" : undefined}
                      aria-label={`${i + 1}번 슬라이드: ${x.name}`}
                      className={`grid h-11 min-w-9 place-items-center font-mono text-[14px] font-semibold tabular-nums transition-colors duration-150 ${i === cur ? "text-fg" : "text-fg-subtle [@media(hover:hover)]:hover:text-fg-muted"}`}
                    >
                      <span className={`border-b-2 pb-0.5 ${i === cur ? "border-accent" : "border-transparent"}`}>{pad(i + 1)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </div>

        <button type="button" onClick={() => go(1)} className={`${nav} hidden flex-none xl:flex`} aria-label="다음 슬라이드">
          다음
          <Icon d={ARROW} />
        </button>
      </div>
      {/* 좁은 화면: 이전/다음을 틀 아래에 */}
      <div className="flex justify-between px-3 pb-8 md:px-8 xl:hidden">
        <button type="button" onClick={() => go(-1)} className={`${nav} flex`} aria-label="이전 슬라이드">
          <Icon d={ARROW} className="rotate-180" />
          이전
        </button>
        <button type="button" onClick={() => go(1)} className={`${nav} flex`} aria-label="다음 슬라이드">
          다음
          <Icon d={ARROW} />
        </button>
      </div>
    </section>
  );
}
