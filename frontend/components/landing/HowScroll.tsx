"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { CLIPS } from "@/components/landing/media";
import { ARROW, Icon, WRAP } from "@/components/landing/ui";

const LINES = [
  { big: "긴 영상 하나를 올리면", small: "30분 · 1080p 이하 영상 하나. 브라우저에서 바로 올라가요. 주인공을 고르면 나머지 얼굴은 흐리게 가려요." },
  { big: "이야기 흐름을 보고 AI가 구간을 골라", small: "말과 장면을 함께 읽고 볼 만한 구간을 2~5개 골라요. 고른 자리는 원본 타임라인에 그대로 보여 드려요." },
  { big: "세로 숏폼과 자막으로 돌려드려요", small: "9:16으로 다시 잡고 자막과 첫 화면 제목을 입혀요. 마음에 드는 것만 내려받으면 돼요." },
];
const OUTS = [CLIPS.surfBelong, CLIPS.skiRun, CLIPS.xianBurger];
/** 원본 타임라인(장식)의 고른 구간, 원본 길이에 대한 %. */
const RANGES = [
  [10, 21],
  [43, 52],
  [70, 82],
];

/**
 * 스크롤 문장(시안 B): 왼쪽 세 줄 중 지금 줄만 밝게, 오른쪽 그림은 붙어서 따라온다(넓은 화면).
 * 지금 줄은 화면 가운데 띠에 들어온 줄이다. 흐린 줄도 큰 글자 기준 대비 3:1 이상(white/40)을 지킨다.
 */
export function HowScroll() {
  const [cur, setCur] = useState(0);
  const refs = useRef<(HTMLLIElement | null)[]>([]);

  useEffect(() => {
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) if (e.isIntersecting) setCur(Number((e.target as HTMLElement).dataset.i));
      },
      { rootMargin: "-45% 0px -45% 0px" },
    );
    refs.current.forEach((el) => el && io.observe(el));
    return () => io.disconnect();
  }, []);

  return (
    <section aria-labelledby="how-title" className="py-20 md:py-32">
      <div className={`${WRAP} grid gap-12 lg:grid-cols-[minmax(0,1fr)_minmax(0,30rem)] lg:gap-20`}>
        <div className="flex flex-col">
          <h2 id="how-title" className="m-0 text-[17px] font-medium text-fg-muted md:text-[19px]">
            숏폼은 이렇게 만들어요
          </h2>
          <ol className="m-0 mt-6 flex list-none flex-col gap-10 p-0 md:mt-8 lg:gap-[22vh] lg:pb-[12vh]">
            {LINES.map((l, i) => (
              <li key={i} ref={(el) => { refs.current[i] = el; }} data-i={i} className="flex flex-col gap-3">
                <span
                  className={`text-[clamp(26px,2.9vw,40px)] font-bold leading-[1.3] tracking-[-0.035em] transition-colors duration-300 ${i === cur ? "text-fg" : "text-white/40"}`}
                >
                  {l.big}
                </span>
                <span className="max-w-[30em] text-[15px] leading-[1.7] text-fg-muted md:text-[16px]">{l.small}</span>
              </li>
            ))}
          </ol>
          <div className="mt-10 flex flex-wrap items-center gap-6">
            <Link
              href="/c/shorts"
              className="inline-flex h-12 items-center gap-2 rounded-[10px] border border-line-strong px-5 text-[15px] font-semibold text-fg no-underline transition-colors duration-150 [@media(hover:hover)]:hover:bg-raised"
            >
              만드는 순서 더 보기
              <Icon d={ARROW} className="hot-nudge" />
            </Link>
            <span aria-hidden="true" className="flex items-center gap-2.5 font-mono text-[13px] font-semibold text-fg-subtle">
              {String(cur + 1).padStart(2, "0")}
              <span className="relative block h-0.5 w-28 bg-white/15">
                <span className="absolute inset-y-0 left-0 w-full origin-left bg-fg transition-transform duration-300" style={{ transform: `scaleX(${(cur + 1) / LINES.length})` }} />
              </span>
              {String(LINES.length).padStart(2, "0")}
            </span>
          </div>
        </div>

        {/* 오른쪽 그림: 원본 → 타임라인에서 고른 구간 → 9:16 결과물. 지금 줄에 맞는 부분이 밝아진다. */}
        <figure aria-hidden="true" className="m-0 lg:sticky lg:top-28 lg:self-start">
          <div className="deck flex flex-col gap-5 overflow-hidden rounded-3xl border border-white/10 pb-5">
            <div className={`relative aspect-[16/9] overflow-hidden transition-opacity duration-300 ${cur === 0 ? "opacity-100" : "opacity-60"}`}>
              <img src={`/landing/${CLIPS.surfBelong.name}.jpg`} alt="" className="absolute inset-0 size-full object-cover object-[50%_55%]" />
              <span className="absolute left-4 top-4 rounded-md bg-black/60 px-2 py-1 font-mono text-[12px] font-semibold text-white">원본 34:12</span>
            </div>
            <span className="relative mx-5 block h-2 rounded-full bg-white/10">
              {RANGES.map(([a, b]) => (
                <span
                  key={a}
                  className={`absolute inset-y-0 rounded-full transition-colors duration-300 ${cur >= 1 ? "bg-accent" : "bg-white/25"}`}
                  style={{ left: `${a}%`, width: `${b - a}%` }}
                />
              ))}
            </span>
            <div className="mx-5 grid grid-cols-3 gap-3">
              {OUTS.map((c, i) => (
                <div
                  key={c.name}
                  className={`overflow-hidden rounded-lg transition-[opacity,transform] duration-300 ${cur === 2 ? "opacity-100" : "translate-y-1 opacity-35"}`}
                  style={{ transitionDelay: cur === 2 ? `${i * 80}ms` : "0ms" }}
                >
                  <img src={`/landing/${c.name}.jpg`} alt="" width={540} height={960} className="block aspect-[9/16] w-full object-cover" />
                </div>
              ))}
            </div>
          </div>
        </figure>
      </div>
    </section>
  );
}
