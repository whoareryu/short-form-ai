"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

/**
 * 아래에 떠 있는 입구: 어두운 스튜디오 판(.deck) 위 버튼 둘. 첫 화면 버튼(#hero-cta)이 화면 위로 나가면 올라오고,
 * 다시 보이거나 꼬리(#site-footer)가 화면에 들어오면 내려가 출처·약관 글을 가리지 않는다.
 * 본문의 같은 입구 버튼([data-cta-hide], 할 수 있는 일 카드의 버튼)이 화면에 보이는 동안에도 내려가 그 버튼을 가리지 않는다.
 * 숨은 동안은 inert라 탭 순서와 화면 읽기 도구에서 빠진다. 아이폰 홈 막대 자리(safe-area)만큼 더 띄운다.
 * 모양(2026-12-17 지시서): 반투명 어두운 유리 캡슐(뒤를 흐림 + 위쪽 얇은 빛 테두리). 올라올 때 0.45초 동안 살짝 커지며 떠오르고,
 * 주 버튼 화살표는 호버·포커스하면 3px 앞으로 민다.
 */
export function StickyCta() {
  const [show, setShow] = useState(false);

  useEffect(() => {
    const hero = document.getElementById("hero-cta");
    const footer = document.getElementById("site-footer");
    if (!hero) return;
    const inline = document.querySelectorAll("[data-cta-hide]");
    let passed = false;
    let atFooter = false;
    const seen = new Set<Element>(); // 지금 화면에 보이는 본문 입구 버튼
    const update = () => setShow(passed && !atFooter && seen.size === 0);
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) {
        if (e.target === hero) passed = !e.isIntersecting && e.boundingClientRect.top < 0;
        else if (e.target === footer) atFooter = e.isIntersecting;
        else if (e.isIntersecting) seen.add(e.target);
        else seen.delete(e.target);
      }
      update();
    });
    io.observe(hero);
    if (footer) io.observe(footer);
    inline.forEach((el) => io.observe(el));
    return () => io.disconnect();
  }, []);

  return (
    <div
      inert={!show}
      data-show={show}
      className="fixed inset-x-3 bottom-[max(0.75rem,env(safe-area-inset-bottom))] z-40 flex justify-center transition-[translate,scale,opacity] duration-[450ms] ease-[var(--ease-out)] data-[show=false]:pointer-events-none data-[show=false]:translate-y-[calc(100%+24px)] data-[show=false]:scale-95 data-[show=false]:opacity-0 md:bottom-6"
    >
      <nav
        aria-label="바로 만들기"
        className="deck flex w-full max-w-[520px] items-center md:max-w-none gap-1.5 rounded-full border border-white/10 bg-[rgb(17_24_39/0.82)] p-1.5 shadow-[inset_0_1px_0_rgb(255_255_255/0.12),0_2px_6px_rgb(15_23_42/0.14),0_20px_44px_-16px_rgb(15_23_42/0.5)] backdrop-blur-xl backdrop-saturate-150 md:w-auto md:gap-2 md:pl-6"
      >
        <span className="hidden whitespace-nowrap pr-2 text-[15px] font-semibold text-fg md:inline">영상 제작·편집, 지금 시작해 보세요</span>
        <Link
          href="/video"
          className="inline-flex h-11 flex-1 items-center justify-center gap-1.5 whitespace-nowrap rounded-full bg-accent px-5 text-[15px] font-bold text-accent-ink no-underline transition-[transform,background-color] duration-150 ease-[cubic-bezier(0.23,1,0.32,1)] active:scale-[0.97] md:flex-none [@media(hover:hover)]:hover:bg-accent-hover"
        >
          숏폼 편집하기
          <svg aria-hidden="true" viewBox="0 0 16 16" className="hot-nudge size-4 flex-none" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
            <path d="M3 8h10M9 4l4 4-4 4" />
          </svg>
        </Link>
        <Link
          href="/photo"
          className="inline-flex h-11 flex-1 items-center justify-center whitespace-nowrap rounded-full border border-line-strong px-5 text-[15px] font-bold text-fg no-underline transition-[transform,background-color] duration-150 ease-[cubic-bezier(0.23,1,0.32,1)] active:scale-[0.97] md:flex-none [@media(hover:hover)]:hover:bg-raised"
        >
          홍보 영상 만들기
        </Link>
      </nav>
    </div>
  );
}
