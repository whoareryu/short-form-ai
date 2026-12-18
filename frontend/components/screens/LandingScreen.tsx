import Link from "next/link";
import type { CSSProperties } from "react";
import { AppHeader } from "@/components/AppHeader";
import { CATEGORIES, type Category } from "@/components/landing/categories";
import { GalleryCard } from "@/components/landing/GalleryCard";
import { INTRO_INIT, IntroReplay, IntroSplash } from "@/components/landing/IntroPlayer";
import { LoopVideo } from "@/components/landing/LoopVideo";
import { Marker } from "@/components/landing/Marker";
import { originOf } from "@/components/landing/media";
import { PlannedStage } from "@/components/landing/PlannedStage";
import { SiteFooter } from "@/components/landing/SiteFooter";
import { Reveal, Tilt } from "@/components/landing/Tilt";
import { ARROW, Icon, WRAP } from "@/components/landing/ui";
import { SERVICE_NAME } from "@/lib/brand";

const pad = (n: number) => String(n).padStart(2, "0");

/**
 * 카테고리 타일: 위는 결과물 미리보기(영상이 있으면 보일 때 재생, 준비 중이면 받게 될 구성 그림), 아래는 이름·한 줄·"영상 + 글".
 * 타일 전체가 카테고리 화면(/c/<slug>)으로 가는 링크다. 마우스를 올리거나 포커스하면 떠오르며 기운다(Tilt card).
 */
function CategoryTile({ c, n }: { c: Category; n: number }) {
  return (
    <Tilt className="h-full rounded-2xl" bodyClassName="deck flex h-full flex-col overflow-hidden border border-white/10 shadow-[0_1px_2px_rgb(15_23_42/0.08),0_14px_32px_-20px_rgb(15_23_42/0.5)]">
      <Link href={`/c/${c.slug}`} className="flex h-full flex-col text-fg no-underline focus-visible:outline-offset-[-3px] focus-visible:outline-white">
        <div className="relative aspect-[4/5] overflow-hidden bg-media">
          {c.cover ? (
            <LoopVideo name={c.cover.name} eager={n === 0} className="hot-zoom absolute inset-0 h-full object-bottom" />
          ) : (
            <div className="absolute inset-0 grid place-items-center bg-[radial-gradient(120%_80%_at_50%_0%,rgb(255_255_255/0.06),transparent)]">
              <PlannedStage kind={c.slug === "vlog" ? "vlog" : "travel"} size="sm" />
            </div>
          )}
          <span aria-hidden="true" className="pointer-events-none absolute inset-x-0 top-0 h-14 bg-gradient-to-b from-black/55 to-transparent" />
          <span aria-hidden="true" className="pointer-events-none absolute left-2.5 top-2.5 font-mono text-[12px] font-semibold tabular-nums text-white/90 md:left-3 md:top-3">
            {pad(n + 1)}
          </span>
          <span
            className={`pointer-events-none absolute right-2 top-2 rounded-md px-1.5 py-1 text-[11px] font-bold leading-none md:right-2.5 md:top-2.5 md:text-xs ${c.ready ? "bg-cobalt text-white" : "bg-white/12 text-white/85 ring-1 ring-white/20 backdrop-blur-sm"}`}
          >
            {c.ready ? "만들 수 있어요" : "준비 중"}
          </span>
        </div>
        <div className="flex flex-1 flex-col gap-1.5 px-3 pb-3.5 pt-3 md:gap-2 md:px-4 md:pb-4 md:pt-3.5">
          <span className="flex items-center justify-between gap-2">
            <span className="font-head text-[17px] font-bold tracking-[-0.02em] md:text-[20px]">{c.name}</span>
            <Icon d={ARROW} className="hot-nudge text-fg-subtle" />
          </span>
          <span className="text-[13px] leading-[1.5] text-fg-muted [text-wrap:pretty] md:text-[14px]">{c.line}</span>
        </div>
      </Link>
    </Tilt>
  );
}

/** 카테고리 한 줄의 왼쪽 머리: 번호·이름, 올리는 것과 받는 것(영상, 글), 카테고리 화면 링크. */
function RowHead({ c, n }: { c: Category; n: number }) {
  return (
    <div className="flex flex-col gap-5">
      <div className="flex items-baseline gap-3">
        <span className="font-mono text-[13px] font-semibold tabular-nums text-fg-subtle">{pad(n + 1)}</span>
        <h3 id={`row-${c.slug}`} className="m-0 text-title-sub text-ink">
          {c.name}
        </h3>
        {!c.ready && <span className="rounded-full border border-line bg-white px-2 py-0.5 text-[12px] font-medium text-fg-muted">준비 중</span>}
      </div>
      <dl className="m-0 grid grid-cols-[4.5rem_minmax(0,1fr)] gap-x-3 gap-y-2 text-[14px] leading-[1.55]">
        <dt className="text-fg-subtle">올리는 것</dt>
        <dd className="m-0 text-fg">{c.input}</dd>
        <dt className="text-fg-subtle">받는 영상</dt>
        <dd className="m-0 text-fg">{c.video}</dd>
        <dt className="text-fg-subtle">받는 글</dt>
        <dd className="m-0 text-fg">{c.text}</dd>
      </dl>
      <Link
        href={`/c/${c.slug}`}
        aria-describedby={`row-${c.slug}`}
        className="inline-flex h-11 items-center gap-1.5 self-start text-[15px] font-semibold text-fg no-underline underline-offset-[3px] [@media(hover:hover)]:hover:underline"
      >
        {c.ready ? "자세히 보고 만들기" : "어떻게 만들지 보기"}
        <Icon d={ARROW} className="hot-nudge" />
      </Link>
    </div>
  );
}

/** /: 위쪽 메뉴와 같은 카테고리 넷을 타일로 보여 주고, 아래에서 카테고리별 예시와 받는 것을 한 줄씩 보여 준다. 로그인 없이 볼 수 있다. */
export function LandingScreen() {
  return (
    <>
      <AppHeader light contained nav />
      <main id="main" className="flex flex-col">
        {/* 첫 그리기 전에 인트로를 틀지 정한다(IntroPlayer). */}
        <script dangerouslySetInnerHTML={{ __html: INTRO_INIT }} />
        <IntroSplash />

        {/* 첫 화면: 큰 질문 하나와 오른쪽 아래 설명, 그 아래 카테고리 타일 넷 */}
        <section aria-labelledby="hero-title" className="scene overflow-x-clip bg-white">
          <div className={`${WRAP} flex flex-col gap-10 pb-16 pt-10 md:gap-12 md:pb-24 md:pt-14`}>
            <div className="hero-enter grid gap-6 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)] lg:items-end lg:gap-14">
              <div className="flex flex-col items-start gap-6">
                <p className="m-0 inline-flex min-h-8 flex-wrap items-center gap-x-2.5 gap-y-1 rounded-full border border-line bg-paper px-3.5 py-1.5 text-[13px] leading-none">
                  <span className="font-bold tracking-[-0.01em] text-fg">{SERVICE_NAME}</span>
                  <span aria-hidden="true" className="h-3 w-px bg-line-strong/50" />
                  <span className="font-medium text-fg-muted">컷픽 · AI 영상 제작·편집</span>
                </p>
                <h1 id="hero-title" className="m-0 text-title-hero text-ink">
                  오늘은
                  <br />
                  무엇을 만들까요?
                </h1>
              </div>
              <div className="flex flex-col items-start gap-4 lg:pb-2">
                <p className="m-0 max-w-[28em] text-[16px] leading-[1.7] text-fg-muted [text-wrap:pretty] md:text-[17px]">
                  만들 것을 고르면 거기에 맞게 영상을 다듬고 글도 함께 붙여 드려요. 숏폼, 마케팅 영상, 여행일지는 지금 바로 만들 수 있고,
                  브이로그는 준비하고 있어요.
                </p>
                <IntroReplay className="inline-flex h-11 items-center gap-2 text-[14px] font-semibold text-fg-muted transition-colors duration-150 [@media(hover:hover)]:hover:text-fg" />
              </div>
            </div>

            <Reveal as="ul" replay={false} threshold={0.1} className="m-0 grid list-none grid-cols-2 gap-3 p-0 md:gap-5 lg:grid-cols-4">
              {CATEGORIES.map((c, i) => (
                <li key={c.slug} className="rv-card" style={{ "--d": `${i * 70}ms` } as CSSProperties}>
                  <CategoryTile c={c} n={i} />
                </li>
              ))}
            </Reveal>
          </div>
        </section>

        {/* 카테고리별 예시: 한 줄에 한 카테고리. 왼쪽은 받는 것, 오른쪽은 실제 결과물(준비 중이면 받게 될 구성 그림). */}
        <section aria-labelledby="examples-title" className="scene overflow-x-clip border-t border-line bg-paper">
          <div className={`${WRAP} flex flex-col gap-10 py-20 md:gap-14 md:py-28`}>
            <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between md:gap-10">
              <div className="flex flex-col gap-4">
                <Marker n="01" tc="00:00:12:00">
                  카테고리별 예시
                </Marker>
                <h2 id="examples-title" className="m-0 text-title-page text-ink">
                  영상과 글을 함께 받아요
                </h2>
              </div>
              <p className="m-0 max-w-[30em] leading-[1.7] text-fg-muted [text-wrap:pretty]">
                예시는 CutPick이 실제로 만든 결과물에서 몇 초씩 잘라 소리 없이 보여 드려요. 숏폼 원본 영상의 출처는 페이지 아래에 적었어요.
              </p>
            </div>

            <div className="flex flex-col">
              {CATEGORIES.map((c, i) => (
                <article
                  key={c.slug}
                  aria-labelledby={`row-${c.slug}`}
                  className="grid gap-6 border-t border-line py-10 first:border-t-0 first:pt-0 last:pb-0 md:py-12 lg:grid-cols-[19rem_minmax(0,1fr)] lg:gap-12"
                >
                  <RowHead c={c} n={i} />
                  {c.ready && c.clips.length > 0 ? (
                    <ul className="-mx-5 m-0 flex list-none snap-x snap-mandatory gap-3 overflow-x-auto px-5 pb-2 md:mx-0 md:grid md:grid-cols-5 md:gap-4 md:overflow-visible md:px-0 md:pb-0">
                      {c.clips.map((clip) => (
                        <li key={clip.name} className="w-[44%] flex-none snap-start min-[480px]:w-[34%] md:w-auto">
                          <GalleryCard clip={clip} origin={originOf(clip)} />
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <div className="grid gap-5 rounded-2xl border border-dashed border-line-strong/40 bg-white p-5 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] md:items-center md:p-7">
                      <div className="deck flex h-[240px] items-center justify-center rounded-xl border border-white/10">
                        <PlannedStage kind={c.slug === "vlog" ? "vlog" : "travel"} size="md" />
                      </div>
                      <div className="flex flex-col gap-3">
                        <p className="m-0 font-semibold text-fg">{c.ready ? "예시를 준비하고 있어요" : "아직 만들 수 없어요"}</p>
                        <p className="m-0 text-[15px] leading-[1.7] text-fg-muted [text-wrap:pretty]">
                          {c.ready
                            ? "그림은 받게 될 구성을 그린 거예요. 실제로 만든 예시는 곧 이 자리에 올려 둘게요. 지금 바로 만들어 볼 수 있어요."
                            : "그림은 받게 될 구성을 그린 거예요. 실제 예시는 준비가 끝나면 이 자리에 올려 둘게요. 그동안 찍어 둔 영상은 숏폼으로 먼저 만들어 볼 수 있어요."}
                        </p>
                        <Link
                          href={c.ready && c.href ? c.href : "/c/shorts"}
                          className="inline-flex h-11 items-center gap-1.5 self-start text-[15px] font-semibold text-accent-text no-underline underline-offset-[3px] [@media(hover:hover)]:hover:underline"
                        >
                          {c.ready && c.cta ? c.cta : "숏폼·릴스로 먼저 만들기"}
                          <Icon d={ARROW} className="hot-nudge" />
                        </Link>
                      </div>
                    </div>
                  )}
                </article>
              ))}
            </div>
          </div>
        </section>
      </main>
      <SiteFooter />
    </>
  );
}
