"use client";

import { useEffect, useRef, useState } from "react";
import { GalleryCard } from "@/components/landing/GalleryCard";
import { CLIPS, originOf } from "@/components/landing/media";
import { ARROW, Icon, WRAP } from "@/components/landing/ui";

const ITEMS = [CLIPS.surfBelong, CLIPS.xianBurger, CLIPS.latte, CLIPS.skiRun, CLIPS.xianDumpling, CLIPS.skiMountain, CLIPS.latteScenes];

/** 결과물 가로 띠(시안 A): 실제로 만든 결과물 카드를 옆으로 넘겨 본다. 이전/다음은 한 화면 폭씩 움직이고 끝에 닿으면 꺼진다. */
export function ResultStrip() {
  const list = useRef<HTMLUListElement>(null);
  const [edge, setEdge] = useState({ start: true, end: false });

  useEffect(() => {
    const el = list.current;
    if (!el) return;
    const sync = () => setEdge({ start: el.scrollLeft < 4, end: el.scrollLeft + el.clientWidth > el.scrollWidth - 4 });
    sync();
    el.addEventListener("scroll", sync, { passive: true });
    window.addEventListener("resize", sync);
    return () => {
      el.removeEventListener("scroll", sync);
      window.removeEventListener("resize", sync);
    };
  }, []);

  const move = (d: number) => {
    const el = list.current;
    if (!el) return;
    const smooth = !matchMedia("(prefers-reduced-motion: reduce)").matches;
    el.scrollBy({ left: d * el.clientWidth * 0.8, behavior: smooth ? "smooth" : "auto" });
  };
  const btn =
    "grid size-11 place-items-center rounded-full border border-line-strong text-fg transition-[opacity,background-color] duration-150 disabled:opacity-35 [@media(hover:hover)]:enabled:hover:bg-raised";

  return (
    <section aria-labelledby="results-title" className="py-20 md:py-28">
      <div className={`${WRAP} flex flex-col gap-10`}>
        <div className="flex items-end justify-between gap-6">
          <div className="flex flex-col gap-3">
            <h2 id="results-title" className="m-0 text-title-page text-ink">
              CutPick이 실제로 만든
              <br />
              결과물이에요
            </h2>
            <p className="m-0 max-w-[34em] text-[15px] leading-[1.7] text-fg-muted">
              결과물에서 몇 초씩 잘라 소리 없이 보여 드려요. 숏폼 원본은 CC BY 영상이고 출처는 아래에 적었어요.
            </p>
          </div>
          <div className="hidden flex-none gap-2 md:flex">
            <button type="button" className={btn} onClick={() => move(-1)} disabled={edge.start} aria-label="이전 결과물">
              <Icon d={ARROW} className="rotate-180" />
            </button>
            <button type="button" className={btn} onClick={() => move(1)} disabled={edge.end} aria-label="다음 결과물">
              <Icon d={ARROW} />
            </button>
          </div>
        </div>
      </div>
      <ul
        ref={list}
        className="m-0 mt-10 flex list-none snap-x snap-mandatory gap-4 overflow-x-auto p-0 pb-4 [scroll-padding-inline:max(1.25rem,calc((100vw-1200px)/2+2.5rem))] [scrollbar-width:none] md:gap-5"
        style={{ paddingInline: "max(1.25rem, calc((100vw - 1200px) / 2 + 2.5rem))" }}
      >
        {ITEMS.map((c) => (
          <li key={c.name} className="w-[46%] flex-none snap-start min-[480px]:w-[36%] md:w-[240px] lg:w-[260px]">
            <GalleryCard clip={c} origin={originOf(c)} />
          </li>
        ))}
      </ul>
    </section>
  );
}
