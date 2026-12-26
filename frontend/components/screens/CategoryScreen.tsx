import Link from "next/link";
import type { CSSProperties } from "react";
import { AppHeader } from "@/components/AppHeader";
import { CATEGORIES, type Category } from "@/components/landing/categories";
import { GalleryCard } from "@/components/landing/GalleryCard";
import { HeroDeck } from "@/components/landing/HeroDeck";
import { Marker } from "@/components/landing/Marker";
import { originOf } from "@/components/landing/media";
import { PhotoReel } from "@/components/landing/PhotoReel";
import { PlannedStage } from "@/components/landing/PlannedStage";
import { SiteFooter } from "@/components/landing/SiteFooter";
import { Steps } from "@/components/landing/Steps";
import { Reveal, Tilt } from "@/components/landing/Tilt";
import { ARROW, Icon, PRIMARY, SECONDARY, WRAP } from "@/components/landing/ui";
import { Highlight } from "@/components/ui/Mark";

/** 오른쪽 그림: 숏폼은 편집기 창(HeroDeck), 마케팅 영상은 사진 → 홍보 영상(PhotoReel), 나머지(여행일지, 준비 중)는 받게 될 구성 그림. */
function Stage({ c }: { c: Category }) {
  if (c.slug === "shorts") return <HeroDeck />;
  return (
    <div className="hero-deck">
      <Tilt kind="stage" className="rounded-2xl" bodyClassName="deck flex h-[360px] items-center justify-center overflow-hidden border border-white/10 px-5 py-6 md:h-[440px]">
        {c.slug === "marketing" ? <PhotoReel /> : <PlannedStage kind={c.slug === "vlog" ? "vlog" : "travel"} />}
      </Tilt>
    </div>
  );
}

/**
 * /c/<slug>: 카테고리 하나의 소개. 무엇을 올리고 무엇(영상과 글)을 받는지 적고, 만들 수 있으면 기존 흐름(/video, /photo)으로 보낸다.
 * 준비 중이면 올리기 단추를 두지 않고 "준비 중" 상태만 알린다. 그동안 숏폼으로 먼저 만들 수 있다는 길과 숏폼 예시를 둔다(숏폼으로 만든 것이라고 적는다).
 */
export function CategoryScreen({ c }: { c: Category }) {
  const n = CATEGORIES.indexOf(c) + 1;
  return (
    <>
      <AppHeader light contained nav={c.slug} />
      <main id="main" className="flex flex-col">
        <section aria-labelledby="cat-title" className="scene overflow-x-clip bg-surface">
          <div className={`${WRAP} grid grid-cols-1 gap-12 pb-16 pt-10 md:pb-24 md:pt-14 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:items-center lg:gap-14`}>
            <div className="hero-enter flex flex-col items-start">
              <p className="m-0 flex items-center gap-3 text-[13px]">
                <span className="font-mono font-semibold tabular-nums text-fg">
                  {String(n).padStart(2, "0")}
                  <span className="text-fg-subtle"> / {String(CATEGORIES.length).padStart(2, "0")}</span>
                </span>
                <span aria-hidden="true" className="h-px w-8 bg-line-strong md:w-12" />
                <span className="font-semibold text-fg-muted">{c.name}</span>
                {!c.ready && <span className="rounded-full border border-line bg-paper px-2 py-0.5 text-[12px] font-medium text-fg-muted">준비 중</span>}
              </p>
              <h1 id="cat-title" className="m-0 mt-6 font-display text-display-section text-ink md:mt-7">
                {/* 마지막 줄 하나에만 형광펜(포인트 문구는 구간당 한 곳) */}
                {c.title.split("\n").map((line, i, all) => (
                  <span key={i} className="block">
                    {i === all.length - 1 ? <Highlight draw>{line}</Highlight> : line}
                  </span>
                ))}
              </h1>
              <p className="m-0 mt-5 max-w-[32em] text-[16px] leading-[1.7] text-fg-muted [text-wrap:pretty] md:mt-6 md:text-[17px]">{c.desc}</p>

              <dl className="m-0 mt-8 grid w-full grid-cols-[5.5rem_minmax(0,1fr)] border-y border-line text-[15px] leading-[1.55] md:mt-10">
                {[
                  ["올리는 것", c.input],
                  ["받는 영상", c.video],
                  ["받는 글", c.text],
                ].map(([k, v], i) => (
                  <div key={k} className={`col-span-2 grid grid-cols-subgrid py-3.5 ${i > 0 ? "border-t border-line" : ""}`}>
                    <dt className="text-fg-subtle">{k}</dt>
                    <dd className="m-0 text-fg">{v}</dd>
                  </div>
                ))}
              </dl>

              {c.ready && c.href ? (
                <div className="mt-8 flex w-full flex-col gap-3 min-[420px]:w-auto min-[420px]:flex-row md:mt-10">
                  <Link href={c.href} className={`${PRIMARY} min-[420px]:min-w-[12rem]`}>
                    {c.cta}
                    <Icon d={ARROW} className="hot-nudge" />
                  </Link>
                </div>
              ) : (
                <div className="mt-8 flex w-full flex-col gap-4 rounded-xl border border-line bg-paper p-4 md:mt-10 md:p-5">
                  <p className="m-0 flex items-center gap-2 font-semibold text-fg">
                    <span aria-hidden="true" className="size-2 rounded-full bg-off" />
                    지금은 준비 중이라 올릴 수 없어요
                  </p>
                  <p className="m-0 text-[14px] leading-[1.65] text-fg-muted [text-wrap:pretty]">
                    만드는 방법은 준비하면서 바뀔 수 있어요. 그동안 찍어 둔 영상은 숏폼으로 먼저 만들어 볼 수 있어요.
                  </p>
                  <Link href="/c/shorts" className={`${SECONDARY} h-11 self-start px-5 text-[14px]`}>
                    숏폼·릴스로 먼저 만들기
                    <Icon d={ARROW} className="hot-nudge" />
                  </Link>
                </div>
              )}
            </div>
            <Stage c={c} />
          </div>
        </section>

        {c.slug === "shorts" && <Steps />}

        {/* 만들 수 있는데 아직 실제 결과물 예시가 없으면(여행일지) 예시 칸을 두지 않는다. 가짜 예시를 채우지 않는다 */}
        {!(c.ready && c.clips.length === 0) && (
        <section aria-labelledby="cat-examples" className="scene overflow-x-clip border-t border-line bg-paper">
          <div className={`${WRAP} flex flex-col gap-10 py-20 md:gap-12 md:py-28`}>
            <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between md:gap-10">
              <div className="flex flex-col gap-4">
                <Marker n={c.slug === "shorts" ? "03" : "02"} tc="00:00:21:12">
                  {c.ready ? "예시" : "지금 할 수 있는 것"}
                </Marker>
                <h2 id="cat-examples" className="m-0 text-title-page text-ink">
                  {c.ready ? `CutPick이 만든 ${c.name}` : "숏폼으로 먼저 만든 예시"}
                </h2>
              </div>
              <p className="m-0 max-w-[30em] leading-[1.7] text-fg-muted [text-wrap:pretty]">
                {c.ready
                  ? "손대지 않은 결과물에서 몇 초씩 잘라 소리 없이 보여 드려요."
                  : `${c.name} 결과물이 아니에요. 비슷한 영상을 지금 있는 숏폼 편집으로 만든 결과물이에요.`}
              </p>
            </div>
            <Reveal as="ul" replay={false} threshold={0.1} className="m-0 grid list-none grid-cols-2 gap-3 p-0 md:grid-cols-4 md:gap-5 lg:grid-cols-5">
              {c.clips.map((clip, i) => (
                <li key={clip.name} className="rv-card" style={{ "--d": `${i * 60}ms` } as CSSProperties}>
                  <GalleryCard clip={clip} origin={originOf(clip)} />
                </li>
              ))}
            </Reveal>
          </div>
        </section>
        )}
      </main>
      <SiteFooter credits={c.clips.length > 0} />
    </>
  );
}
