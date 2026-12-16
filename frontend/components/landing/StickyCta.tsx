"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

/**
 * 아래에 떠 있는 입구: 어두운 스튜디오 판(.deck) 위 버튼 둘. 첫 화면 버튼(#hero-cta)이 화면 위로 나가면 올라오고,
 * 다시 보이거나 꼬리(#site-footer)가 화면에 들어오면 내려가 출처·약관 글을 가리지 않는다.
 * 숨은 동안은 inert라 탭 순서와 화면 읽기 도구에서 빠진다. 아이폰 홈 막대 자리(safe-area)만큼 더 띄운다.
 */
export function StickyCta() {
  const [show, setShow] = useState(false);

  useEffect(() => {
    const hero = document.getElementById("hero-cta");
    const footer = document.getElementById("site-footer");
    if (!hero) return;
    let passed = false;
    let atFooter = false;
    const update = () => setShow(passed && !atFooter);
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) {
        if (e.target === hero) passed = !e.isIntersecting && e.boundingClientRect.top < 0;
        else atFooter = e.isIntersecting;
      }
      update();
    });
    io.observe(hero);
    if (footer) io.observe(footer);
    return () => io.disconnect();
  }, []);

  return (
    <div
      inert={!show}
      data-show={show}
      className="fixed inset-x-3 bottom-[max(0.75rem,env(safe-area-inset-bottom))] z-40 flex justify-center transition-[transform,opacity] duration-300 ease-[cubic-bezier(0.23,1,0.32,1)] data-[show=false]:pointer-events-none data-[show=false]:translate-y-[calc(100%+24px)] data-[show=false]:opacity-0 md:bottom-6"
    >
      <nav
        aria-label="바로 만들기"
        className="deck flex w-full max-w-[520px] items-center gap-1.5 rounded-2xl border border-white/10 p-1.5 shadow-[0_2px_6px_rgb(15_23_42/0.12),0_16px_40px_-16px_rgb(15_23_42/0.45)] md:w-auto md:gap-2 md:pl-5"
      >
        <span className="hidden whitespace-nowrap pr-2 text-[15px] font-semibold text-fg md:inline">영상 제작·편집, 지금 시작해 보세요</span>
        <Link
          href="/video"
          className="inline-flex h-11 flex-1 items-center justify-center whitespace-nowrap rounded-[10px] bg-accent px-5 text-[15px] font-bold text-accent-ink no-underline transition-[transform,background-color] duration-150 ease-[cubic-bezier(0.23,1,0.32,1)] active:scale-[0.97] md:flex-none [@media(hover:hover)]:hover:bg-accent-hover"
        >
          숏폼 편집하기
        </Link>
        <Link
          href="/photo"
          className="inline-flex h-11 flex-1 items-center justify-center whitespace-nowrap rounded-[10px] border border-line-strong px-5 text-[15px] font-bold text-fg no-underline transition-[transform,background-color] duration-150 ease-[cubic-bezier(0.23,1,0.32,1)] active:scale-[0.97] md:flex-none [@media(hover:hover)]:hover:bg-raised"
        >
          홍보 영상 만들기
        </Link>
      </nav>
    </div>
  );
}
