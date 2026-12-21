import Link from "next/link";
import type { CSSProperties } from "react";
import { AppHeader } from "@/components/AppHeader";
import { CATEGORIES, type Category, type CategorySlug } from "@/components/landing/categories";
import { HeroFrame } from "@/components/landing/HeroFrame";
import { HowScroll } from "@/components/landing/HowScroll";
import { IntroSplash } from "@/components/landing/IntroPlayer";
import { INTRO_INIT } from "@/components/landing/introInit";
import { ResultStrip } from "@/components/landing/ResultStrip";
import { SiteFooter } from "@/components/landing/SiteFooter";
import { Reveal } from "@/components/landing/Tilt";
import { ARROW, Icon, WRAP } from "@/components/landing/ui";

/** 카테고리 판의 알약 이름표 둘(시안 A). 첫 알약에 작은 사진을 붙인다(있으면). */
const PILLS: Record<CategorySlug, [string, string]> = {
  shorts: ["숏폼", "릴스"],
  marketing: ["사진", "홍보 영상"],
  vlog: ["하루", "브이로그"],
  travel: ["여행", "일지"],
};

/** 판 오른쪽 그림: 결과물 표지가 있으면 살짝 기운 9:16 카드, 없으면 받게 될 글(종이 한 장). */
function BoardArt({ c }: { c: Category }) {
  if (c.cover) {
    return (
      <span className="absolute -bottom-6 right-4 w-[38%] rotate-[8deg] overflow-hidden rounded-xl shadow-[0_18px_40px_-16px_rgb(0_0_0/0.8)] ring-1 ring-white/10 transition-transform duration-300 ease-[cubic-bezier(0.23,1,0.32,1)] group-hover:rotate-[4deg]">
        <img src={`/landing/${c.cover.name}.jpg`} alt="" width={540} height={960} className="block aspect-[9/16] w-full object-cover" />
      </span>
    );
  }
  return (
    <span className="absolute bottom-6 right-5 flex aspect-[3/4] w-[36%] flex-col gap-1.5 rounded-lg bg-[#f6f3ec] p-3 shadow-[0_18px_40px_-16px_rgb(0_0_0/0.8)]">
      <span className="block h-1.5 w-1/2 rounded-sm bg-[#1f2937]/70" />
      {[1, 0.85, 0.95, 0.6, 1, 0.75].map((w, i) => (
        <span key={i} className={`block h-1 rounded-sm ${i === 3 ? "bg-[#b8892a]/70" : "bg-[#1f2937]/20"}`} style={{ width: `${w * 100}%` }} />
      ))}
    </span>
  );
}

/** 카테고리 둥근 판(시안 A): 위는 판(알약 이름표, 상태, 그림), 아래는 이름·한 줄·자세히. 전체가 카테고리 화면 링크다. */
function CategoryBoard({ c }: { c: Category }) {
  const [a, b] = PILLS[c.slug];
  return (
    <Link href={`/c/${c.slug}`} className="group flex h-full flex-col gap-4 rounded-3xl text-fg no-underline">
      <span className="relative block aspect-[5/4] overflow-hidden rounded-3xl border border-line bg-surface transition-colors duration-200 [@media(hover:hover)]:group-hover:bg-raised">
        <span
          className={`absolute right-4 top-4 rounded-full px-2.5 py-1 text-[12px] font-bold leading-none ${c.ready ? "bg-accent text-accent-ink" : "border border-line-strong text-fg-muted"}`}
        >
          {c.ready ? "만들 수 있어요" : "준비 중"}
        </span>
        <span aria-hidden="true" className="absolute left-5 top-[34%] flex flex-col items-start gap-2.5">
          <span className="inline-flex h-11 items-center gap-2 rounded-full bg-fg pl-4 pr-1.5 text-[17px] font-bold tracking-[-0.02em] text-bg">
            {a}
            {c.cover ? (
              <img src={`/landing/${c.cover.name}.jpg`} alt="" className="h-8 w-12 rounded-full object-cover" />
            ) : (
              <span className="h-8 w-2" />
            )}
          </span>
          <span className="inline-flex h-11 items-center rounded-full bg-fg px-4 text-[17px] font-bold tracking-[-0.02em] text-bg">{b}</span>
        </span>
        <BoardArt c={c} />
      </span>
      <span className="flex flex-col gap-1.5 px-1">
        <span className="font-head text-[19px] font-bold tracking-[-0.02em] text-ink">{c.name}</span>
        <span className="text-[14px] leading-[1.6] text-fg-muted [text-wrap:pretty]">{c.line}</span>
        <span className="mt-1.5 inline-flex items-center gap-1.5 text-[14px] font-semibold text-fg">
          {c.ready ? "자세히" : "어떻게 만들지 보기"}
          <Icon d={ARROW} className="hot-nudge" />
        </span>
      </span>
    </Link>
  );
}

const STEPS = [
  ["영상 올리기", "30분 · 1080p 이하 긴 영상 하나. 브라우저에서 바로 올라가요."],
  ["주인공 고르기", "얼굴 목록에서 주인공을 고르면 나머지 얼굴은 흐리게 가려요."],
  ["자막 살펴보기", "받아 적은 자막을 문장마다 고칠 수 있어요. 그대로 넘어가도 돼요."],
  ["숏폼 받기", "9:16 숏폼 2~5편과 첫 화면 제목. 마음에 드는 것만 내려받아요."],
];

const MARKETING = CATEGORIES.find((c) => c.slug === "marketing");

/** /: 영상 틀(첫 화면) → 스크롤 문장 → 카테고리 판 → 마케팅 배너 → 결과물 띠 → 만드는 순서 → 영상 출처. 로그인 없이 볼 수 있다. */
export function LandingScreen() {
  return (
    <>
      <AppHeader light contained nav />
      <main id="main" className="scene flex flex-col overflow-x-clip bg-bg">
        {/* 첫 그리기 전에 인트로를 틀지 정한다(IntroPlayer). */}
        <script dangerouslySetInnerHTML={{ __html: INTRO_INIT }} />
        <IntroSplash />

        <HeroFrame />
        <HowScroll />

        {/* 카테고리 둥근 판(시안 A) */}
        <section aria-labelledby="categories-title" className="py-20 md:py-28">
          <div className={`${WRAP} flex flex-col gap-10 md:gap-14`}>
            <div className="flex flex-col gap-4">
              <h2 id="categories-title" className="m-0 text-title-page text-ink">
                오늘은
                <br />
                무엇을 만들까요?
              </h2>
              <p className="m-0 max-w-[34em] text-[15px] leading-[1.7] text-fg-muted md:text-[16px]">
                고른 것에 맞춰 영상과 함께 올릴 글까지 드려요. 숏폼, 마케팅 영상, 브이로그, 여행일지 모두 지금 바로 만들 수 있어요.
              </p>
            </div>
            <Reveal as="ul" replay={false} threshold={0.1} className="m-0 grid list-none gap-x-5 gap-y-12 p-0 md:grid-cols-2 lg:grid-cols-4">
              {CATEGORIES.map((c, i) => (
                <li key={c.slug} className="rv-rise" style={{ "--d": `${i * 70}ms` } as CSSProperties}>
                  <CategoryBoard c={c} />
                </li>
              ))}
            </Reveal>
          </div>
        </section>

        {/* 마케팅 영상 넓은 배너(시안 B): 사진 넉 장 위 문장 */}
        {MARKETING && (
          <section aria-labelledby="banner-title" className={WRAP}>
            <div className="relative isolate overflow-hidden rounded-3xl border border-line">
              <div aria-hidden="true" className="grid h-[520px] grid-cols-2 grid-rows-2 md:h-[560px] md:grid-cols-4 md:grid-rows-1">
                {[1, 2, 3, 4].map((n) => (
                  <img key={n} src={`/landing/photo-latte-${n}.jpg`} alt="" className="size-full object-cover" />
                ))}
              </div>
              <span aria-hidden="true" className="absolute inset-0 bg-[linear-gradient(0deg,rgb(10_10_12/0.92)_0%,rgb(10_10_12/0.55)_45%,rgb(10_10_12/0.15)_100%)] md:bg-[linear-gradient(90deg,rgb(10_10_12/0.88)_0%,rgb(10_10_12/0.55)_55%,rgb(10_10_12/0.12)_100%)]" />
              <span className="absolute right-4 top-4 rounded-md bg-black/60 px-2 py-1 text-[12px] font-semibold text-white">가상 상품 · AI 예시</span>
              <div className="absolute inset-x-0 bottom-0 flex flex-col items-start gap-5 p-6 md:p-14">
                <p className="m-0 text-[15px] font-medium text-white/80">{MARKETING.name}</p>
                <h2 id="banner-title" className="m-0 max-w-[16em] text-[clamp(26px,3vw,40px)] font-bold leading-[1.3] tracking-[-0.035em] text-white">
                  사진 몇 장과 두 줄 설명이면,
                  <br />
                  문구와 AI 음성을 넣은 홍보 영상이 나와요.
                </h2>
                <Link
                  href={`/c/${MARKETING.slug}`}
                  className="inline-flex h-12 items-center gap-2 rounded-[10px] border border-white/50 px-5 text-[15px] font-semibold text-white no-underline transition-colors duration-150 [@media(hover:hover)]:hover:bg-white/10"
                >
                  홍보 영상 알아보기
                  <Icon d={ARROW} className="hot-nudge" />
                </Link>
              </div>
            </div>
          </section>
        )}

        <ResultStrip />

        {/* 만드는 순서 번호 목록(시안 A) */}
        <section aria-labelledby="steps-title" className="pb-24 pt-4 md:pb-32">
          <div className={`${WRAP} flex flex-col gap-10`}>
            <h2 id="steps-title" className="m-0 text-title-page text-ink">
              올리고, 고르고,
              <br />
              받으면 끝이에요
            </h2>
            <ol className="m-0 list-none border-t-2 border-fg p-0">
              {STEPS.map(([t, d], i) => (
                <li
                  key={t}
                  className="grid grid-cols-[3rem_minmax(0,1fr)] gap-x-4 gap-y-1.5 border-b border-line py-6 md:grid-cols-[5rem_16rem_minmax(0,1fr)] md:items-baseline md:py-8"
                >
                  <span className="font-mono text-[14px] font-semibold tabular-nums text-accent-text">{String(i + 1).padStart(2, "0")}</span>
                  <span className="text-[20px] font-bold tracking-[-0.02em] text-ink md:text-[24px]">{t}</span>
                  <span className="col-start-2 text-[15px] leading-[1.7] text-fg-muted md:col-start-3">{d}</span>
                </li>
              ))}
            </ol>
            <Link
              href="/video"
              className="inline-flex h-12 items-center gap-2 self-start rounded-[10px] bg-accent px-6 text-[15px] font-bold text-accent-ink no-underline transition-[transform,background-color] duration-150 active:scale-[0.97] [@media(hover:hover)]:hover:bg-accent-hover"
            >
              숏폼 편집하기
              <Icon d={ARROW} className="hot-nudge" />
            </Link>
          </div>
        </section>
      </main>
      <SiteFooter />
    </>
  );
}
