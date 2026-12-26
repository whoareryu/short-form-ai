"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { CATEGORIES, type Category, type CategorySlug } from "@/components/landing/categories";
import { LoopVideo } from "@/components/landing/LoopVideo";
import { CLIPS } from "@/components/landing/media";
import { PlannedStage } from "@/components/landing/PlannedStage";
import { ARROW, Icon, PRIMARY, WRAP } from "@/components/landing/ui";
import { Highlight } from "@/components/ui/Mark";

/** 탭 이름(짧게). 01~04 번호 대신 이름으로 부른다(2026-12-27 경쟁 서비스 비교 반영). */
const TAB: Record<CategorySlug, string> = { shorts: "숏폼", marketing: "마케팅", vlog: "브이로그", travel: "여행" };
/** 원본 타임라인(장식)에서 고른 구간, 원본 길이에 대한 %. */
const RANGES = [
  [10, 21],
  [43, 52],
  [70, 82],
];

/** 시연 카드 안 그림. 숏폼은 원본 → 고른 구간 → 9:16 결과, 마케팅은 사진 넉 장 → 홍보 영상, 브이로그·여행일지는 받게 될 구성. */
function Demo({ c }: { c: Category }) {
  if (c.slug === "shorts") {
    return (
      <div className="flex w-full flex-col gap-4 p-5 md:p-7">
        <div className="relative aspect-[16/9] overflow-hidden rounded-xl">
          <img src={`/landing/${CLIPS.surfBelong.name}.jpg`} alt="" loading="lazy" decoding="async" className="absolute inset-0 size-full object-cover object-[50%_55%]" />
          <span className="absolute left-3 top-3 rounded-md bg-black/65 px-2 py-1 font-mono text-[12px] font-semibold text-white">원본 24:12</span>
        </div>
        <span className="relative block h-2 rounded-full bg-white/10">
          {RANGES.map(([a, b]) => (
            <span key={a} className="absolute inset-y-0 rounded-full bg-accent" style={{ left: `${a}%`, width: `${b - a}%` }} />
          ))}
        </span>
        <div className="grid grid-cols-3 gap-3">
          {[CLIPS.surfBelong, CLIPS.skiRun, CLIPS.xianBurger].map((x, i) =>
            i === 0 ? (
              <div key={x.name} className="overflow-hidden rounded-lg">
                <LoopVideo name={x.name} />
              </div>
            ) : (
              <img key={x.name} src={`/landing/${x.name}.jpg`} alt="" width={540} height={960} loading="lazy" decoding="async" className="block aspect-[9/16] w-full rounded-lg object-cover" />
            ),
          )}
        </div>
      </div>
    );
  }
  if (c.slug === "marketing") {
    return (
      <div className="flex w-full items-center gap-4 p-5 md:gap-6 md:p-7">
        <div className="grid flex-1 grid-cols-2 gap-2">
          {[1, 2, 3, 4].map((n) => (
            <img key={n} src={`/landing/photo-latte-${n}.jpg`} alt="" width={400} height={533} loading="lazy" decoding="async" className="block aspect-[3/4] w-full rounded-lg object-cover" />
          ))}
        </div>
        <Icon d={ARROW} className="size-6 text-fg-muted" />
        <div className="w-[38%] flex-none overflow-hidden rounded-xl ring-2 ring-accent">
          <LoopVideo name={CLIPS.latte.name} />
        </div>
      </div>
    );
  }
  return (
    <div className="flex w-full items-center justify-center p-8 md:p-12">
      <PlannedStage kind={c.slug === "vlog" ? "vlog" : "travel"} size="lg" />
    </div>
  );
}

/**
 * 기능 탭 + 좌우 교차 구간(개편 R4·R5). 첫 화면에서 유일한 밝은 구간(.light, 종이색 바탕)이다.
 * 위쪽 이름 탭 넷은 아래 줄로 가는 바로가기(링크)이고, 화면 가운데에 들어온 줄의 탭이 지금 탭(aria-current)이 된다.
 * 줄마다 시연 카드(먹색)와 이름·제목·설명·버튼 둘을 좌우 번갈아 놓는다. 노랑은 버튼·형광펜 칠로만 쓰고 글자는 먹색이다.
 */
export function FeatureRows() {
  const [cur, setCur] = useState<CategorySlug>("shorts");
  const rows = useRef<(HTMLElement | null)[]>([]);

  useEffect(() => {
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) if (e.isIntersecting) setCur((e.target as HTMLElement).dataset.slug as CategorySlug);
      },
      { rootMargin: "-45% 0px -45% 0px" },
    );
    rows.current.forEach((el) => el && io.observe(el));
    return () => io.disconnect();
  }, []);

  return (
    <section aria-labelledby="features-title" className="light py-24 md:py-32">
      <div className={`${WRAP} flex flex-col gap-10 md:gap-14`}>
        <div className="flex flex-col items-center gap-4 text-center">
          <h2 id="features-title" className="m-0 font-display text-display-section text-ink">
            영상만 주지 않아요,
            <br />
            <Highlight draw>올릴 글까지</Highlight> 같이 드려요
          </h2>
          <p className="m-0 max-w-[32em] text-[15px] leading-[1.7] text-fg-muted md:text-[16px]">
            무엇을 만드느냐에 따라 받는 것이 달라요. 넷 다 지금 바로 만들 수 있어요.
          </p>
        </div>

        <nav aria-label="만들 수 있는 것" className="sticky top-[72px] z-10 self-center">
          <ul className="m-0 flex list-none gap-1 rounded-full border border-line bg-surface/90 p-1 shadow-[0_8px_24px_-16px_rgb(22_23_27/0.4)] backdrop-blur-md">
            {CATEGORIES.map((c) => (
              <li key={c.slug}>
                <a
                  href={`#f-${c.slug}`}
                  aria-current={cur === c.slug ? "true" : undefined}
                  className={`inline-flex h-10 items-center rounded-full px-4 text-[14px] font-bold no-underline transition-colors duration-200 md:h-11 md:px-5 md:text-[15px] ${cur === c.slug ? "bg-ink-light text-paper-light" : "text-fg-muted [@media(hover:hover)]:hover:text-fg"}`}
                >
                  {TAB[c.slug]}
                </a>
              </li>
            ))}
          </ul>
        </nav>

        <div className="flex flex-col gap-20 md:gap-28">
          {CATEGORIES.map((c, i) => (
            <article
              key={c.slug}
              id={`f-${c.slug}`}
              ref={(el) => {
                rows.current[i] = el;
              }}
              data-slug={c.slug}
              aria-labelledby={`f-${c.slug}-title`}
              className="grid scroll-mt-36 items-center gap-8 lg:grid-cols-2 lg:gap-16"
            >
              <div aria-hidden="true" className={`deck flex min-h-[280px] items-center overflow-hidden rounded-3xl md:min-h-[360px] ${i % 2 ? "lg:order-2" : ""}`}>
                <Demo c={c} />
              </div>
              <div className="flex flex-col gap-5">
                <p className="m-0 text-[15px] font-bold text-fg-muted">{c.name}</p>
                <h3 id={`f-${c.slug}-title`} className="m-0 whitespace-pre-line text-[clamp(26px,2.8vw,38px)] font-extrabold leading-[1.25] tracking-[-0.035em] text-ink">
                  {c.title}
                </h3>
                <p className="m-0 max-w-[34em] text-[16px] leading-[1.75] text-fg-muted [text-wrap:pretty]">{c.desc}</p>
                <dl className="m-0 grid gap-x-5 gap-y-2 border-t border-line pt-5 text-[14px] sm:grid-cols-[5rem_minmax(0,1fr)]">
                  <dt className="font-bold text-fg">올리는 것</dt>
                  <dd className="m-0 text-fg-muted">{c.input}</dd>
                  <dt className="font-bold text-fg">받는 것</dt>
                  <dd className="m-0 text-fg-muted">{c.video}</dd>
                </dl>
                <div className="mt-2 flex flex-wrap gap-3">
                  {c.href && (
                    <Link href={c.href} className={PRIMARY}>
                      {c.cta}
                      <Icon d={ARROW} className="hot-nudge" />
                    </Link>
                  )}
                  <Link
                    href={`/c/${c.slug}`}
                    className="inline-flex h-12 items-center justify-center rounded-[10px] border border-line-strong px-6 text-[15px] font-bold text-fg no-underline transition-colors duration-150 [@media(hover:hover)]:hover:bg-raised"
                  >
                    자세히 보기
                  </Link>
                </div>
              </div>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}
