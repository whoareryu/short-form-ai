import Link from "next/link";
import { CATEGORIES, type Category } from "@/components/landing/categories";
import { PlannedStage } from "@/components/landing/PlannedStage";
import { ARROW, Icon, WRAP } from "@/components/landing/ui";

/** 카드 그림: 결과물 표지가 있으면 9:16 표지를 꽉 채우고, 없으면(브이로그·여행일지) 받게 될 구성 그림. */
function Art({ c }: { c: Category }) {
  if (c.cover) {
    return (
      <img
        src={`/landing/${c.cover.name}.jpg`}
        alt=""
        width={540}
        height={960}
        loading="lazy"
        decoding="async"
        className="absolute inset-0 size-full object-cover object-top transition-transform duration-500 ease-[cubic-bezier(0.23,1,0.32,1)] [@media(hover:hover)]:group-hover:scale-[1.04]"
      />
    );
  }
  return (
    <span className="absolute inset-x-0 top-[14%] flex justify-center">
      <PlannedStage kind={c.slug === "vlog" ? "vlog" : "travel"} size="md" />
    </span>
  );
}

/**
 * 용도 카드 줄(개편 R2): 히어로 바로 아래 "무엇을 만들까"를 고르는 큰 카드 넷. 1024px 이상은 한 줄 넷,
 * 그보다 좁으면 옆으로 넘긴다(첫·끝 카드 바깥 여백은 본문 여백과 같다). 카드 전체가 카테고리 화면(/c/<slug>) 링크다.
 */
export function UseCards() {
  return (
    <section aria-labelledby="uses-title" className="pb-24 pt-20 md:pb-32 md:pt-28">
      <div className={`${WRAP} flex flex-col gap-8 md:gap-12`}>
        <div className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between md:gap-10">
          <h2 id="uses-title" className="m-0 font-display text-display-section text-ink">
            오늘은 뭘 만들까요?
          </h2>
          <p className="m-0 max-w-[26em] text-[15px] leading-[1.7] text-fg-muted md:text-right md:text-[16px]">
            고른 것에 맞춰 영상에 함께 올릴 글까지 드려요.
          </p>
        </div>
        <ul className="-mx-5 my-0 flex list-none snap-x snap-mandatory scroll-px-5 gap-4 overflow-x-auto px-5 pb-2 [scrollbar-width:none] md:-mx-10 md:scroll-px-10 md:px-10 lg:mx-0 lg:grid lg:grid-cols-4 lg:gap-5 lg:overflow-visible lg:px-0 lg:pb-0">
          {CATEGORIES.map((c) => (
            <li key={c.slug} className="w-[72%] flex-none snap-start min-[560px]:w-[44%] md:w-[38%] lg:w-auto">
              <Link
                href={`/c/${c.slug}`}
                className="group relative isolate flex aspect-[3/4] flex-col justify-end overflow-hidden rounded-3xl border border-line bg-surface p-5 text-fg no-underline md:p-6"
              >
                <Art c={c} />
                <span
                  aria-hidden="true"
                  className={`absolute inset-0 ${c.cover ? "bg-[linear-gradient(180deg,transparent_35%,rgb(11_12_14/0.92)_88%)]" : ""}`}
                />
                <span className="relative flex flex-col gap-1.5">
                  <span className="text-[22px] font-extrabold tracking-[-0.03em] text-white md:text-[24px]">{c.name}</span>
                  <span className="text-[14px] leading-[1.55] text-white/80 [text-wrap:pretty]">{c.line}</span>
                  <span className="mt-2 inline-flex items-center gap-1.5 text-[14px] font-semibold text-accent">
                    자세히 보기
                    <Icon d={ARROW} className="hot-nudge" />
                  </span>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
