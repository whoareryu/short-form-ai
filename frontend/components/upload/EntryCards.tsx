"use client";

import { useEffect, useRef } from "react";
import { CATEGORIES, type Category, type CategorySlug } from "@/components/landing/categories";
import { CLIPS } from "@/components/landing/media";
import { PlannedStage } from "@/components/landing/PlannedStage";

/** 카드 아래 한 줄: 무엇을 올리면 무엇이 나오는지. 이름·순서는 위쪽 메뉴와 같은 categories.ts를 따른다. */
const LINE: Record<CategorySlug, string> = {
  shorts: "긴 영상 하나 → 숏폼 2~5편",
  marketing: "사진 1~5장 → 홍보 영상 한 편",
  vlog: "하루 찍은 영상 → 브이로그와 일기",
  travel: "여행 사진·영상 → 영상과 여행 일기",
};

const poster = (name: string, className = "") => (
  <img src={`/landing/${name}.jpg`} alt="" width={540} height={960} decoding="async" className={`block h-full w-auto rounded-md object-cover shadow-[0_10px_24px_-12px_rgb(0_0_0/0.8)] ${className}`} />
);

/** 카드 위쪽 그림: 숏폼은 실제 결과물 표지 셋, 마케팅 영상은 넣은 사진 → 홍보 영상 표지, 브이로그·여행일지는 받게 될 구성 그림. */
function Cover({ c }: { c: Category }) {
  if (c.slug === "shorts") {
    return (
      <span className="flex h-full items-end justify-center gap-2 pt-4">
        {poster(CLIPS.skiRun.name, "h-[82%] -rotate-3 transition-transform duration-300 [@media(hover:hover)]:group-hover:-rotate-6")}
        {poster(CLIPS.surfBelong.name, "relative z-[1] h-[96%]")}
        {poster(CLIPS.xianBurger.name, "h-[82%] rotate-3 transition-transform duration-300 [@media(hover:hover)]:group-hover:rotate-6")}
      </span>
    );
  }
  if (c.slug === "marketing") {
    return (
      <span className="flex h-full items-center justify-center gap-3">
        <span className="grid grid-cols-2 gap-1">
          {[1, 2, 3, 4].map((n) => (
            <img key={n} src={`/landing/photo-latte-${n}.jpg`} alt="" width={400} height={533} decoding="async" className="block aspect-[3/4] w-[34px] rounded-[3px] object-cover md:w-[42px]" />
          ))}
        </span>
        <svg aria-hidden="true" viewBox="0 0 16 16" className="size-4 flex-none text-fg-subtle" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
          <path d="M3 8h10M9 4l4 4-4 4" />
        </svg>
        <span className="h-[86%]">{poster(CLIPS.latte.name)}</span>
      </span>
    );
  }
  return (
    <span className="flex h-full items-center justify-center">
      <span className="origin-center scale-[0.82]">
        <PlannedStage kind={c.slug === "vlog" ? "vlog" : "travel"} size="sm" />
      </span>
    </span>
  );
}

/**
 * 업로드 네 화면 위쪽의 "무엇을 만들까요?" 큰 카드 넷(2026-12-27 개편 PR-C). 첫 화면 용도 카드 줄과 같은 모양: 위는 어두운 그림 판, 아래는 이름과 한 줄.
 * 지금 화면의 카드는 노랑 테두리와 "지금 여기" 표시, 다른 카드는 그 업로드 화면으로 가는 링크다.
 * 768px 미만은 옆으로 넘겨 보는 한 줄(지금 화면의 카드가 보이게 줄을 옮겨 둔다), 그 이상은 네 칸 격자다. 다른 화면으로 옮기면 쓰던 입력을 비우도록 일반 링크로 둔다.
 */
export function EntryCards({ active }: { active: CategorySlug }) {
  const list = useRef<HTMLUListElement>(null);
  // 좁은 화면(옆으로 넘기는 줄)에서는 지금 화면의 카드가 보이도록 줄만 옮긴다(페이지는 스크롤하지 않는다).
  useEffect(() => {
    const ul = list.current;
    const li = ul?.querySelector<HTMLElement>('[aria-current="page"]')?.parentElement;
    if (ul && li && ul.scrollWidth > ul.clientWidth) ul.scrollLeft = li.offsetLeft - ul.offsetLeft - 20;
  }, [active]);
  return (
    <nav aria-labelledby="new-project" className="mx-auto flex w-full max-w-[1320px] flex-col gap-4 pt-8 md:px-10 md:pt-12">
      <h2 id="new-project" className="m-0 px-5 text-[15px] font-semibold text-fg-muted md:px-0">
        무엇을 만들까요?
      </h2>
      <ul ref={list} className="m-0 flex list-none snap-x snap-mandatory gap-3 overflow-x-auto scroll-px-5 px-5 pb-1 [scrollbar-width:none] md:grid md:grid-cols-4 md:gap-4 md:overflow-visible md:px-0 md:pb-0 [&::-webkit-scrollbar]:hidden">
        {CATEGORIES.map((c) => {
          const on = c.slug === active;
          return (
            <li key={c.slug} className="flex w-[64%] flex-none snap-start min-[480px]:w-[42%] md:w-auto">
              <a
                href={c.href ?? `/c/${c.slug}`}
                aria-current={on ? "page" : undefined}
                className={`group flex flex-1 flex-col overflow-hidden rounded-2xl border-2 bg-surface text-fg no-underline transition-[border-color,transform] duration-200 active:scale-[0.99] ${on ? "border-accent" : "border-line [@media(hover:hover)]:hover:-translate-y-0.5 [@media(hover:hover)]:hover:border-line-strong"}`}
              >
                <span aria-hidden="true" className="deck relative block h-[132px] overflow-hidden md:h-[164px]">
                  <Cover c={c} />
                  {on && (
                    <span className="absolute left-2.5 top-2.5 z-[2] rounded-full bg-accent px-2.5 py-1 text-[12px] font-bold leading-none text-accent-ink">
                      지금 여기
                    </span>
                  )}
                </span>
                <span className="flex flex-col gap-1 px-4 py-3.5 md:px-5 md:py-4">
                  <strong className="text-[17px] font-bold tracking-[-0.02em] md:text-[18px]">{c.name}</strong>
                  <span className="text-[13px] leading-[1.5] text-fg-muted md:text-[14px]">{LINE[c.slug]}</span>
                </span>
              </a>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
