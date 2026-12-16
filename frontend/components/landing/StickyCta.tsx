"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

/**
 * 아래에 떠 있는 알약 모양 입구. 첫 화면 버튼(#hero-cta)이 화면 밖으로 나가면 올라오고, 다시 보이면 내려간다.
 * 숨은 동안은 inert라 탭 순서와 화면 읽기 도구에서 빠진다.
 */
export function StickyCta() {
  const [show, setShow] = useState(false);

  useEffect(() => {
    const target = document.getElementById("hero-cta");
    if (!target) return;
    const io = new IntersectionObserver(([e]) => setShow(!e.isIntersecting && e.boundingClientRect.top < 0));
    io.observe(target);
    return () => io.disconnect();
  }, []);

  return (
    <div
      inert={!show}
      data-show={show}
      className="fixed inset-x-3 bottom-3 z-40 flex justify-center transition-[transform,opacity] duration-300 ease-[cubic-bezier(0.23,1,0.32,1)] data-[show=false]:pointer-events-none data-[show=false]:translate-y-[calc(100%+16px)] data-[show=false]:opacity-0 md:bottom-6"
    >
      <nav
        aria-label="바로 만들기"
        className="flex w-full max-w-[520px] items-center gap-1.5 rounded-full border border-line-strong bg-surface/90 p-1.5 shadow-modal backdrop-blur-md md:w-auto md:gap-2 md:pl-5"
      >
        <span className="hidden whitespace-nowrap pr-2 text-[15px] font-semibold text-fg md:inline">영상 제작·편집, 지금 시작해 보세요</span>
        <Link
          href="/video"
          className="inline-flex h-11 flex-1 items-center justify-center whitespace-nowrap rounded-full bg-accent px-5 text-[15px] font-bold text-accent-ink no-underline transition-transform duration-150 active:scale-[0.97] md:flex-none"
        >
          숏폼 편집하기
        </Link>
        <Link
          href="/photo"
          className="inline-flex h-11 flex-1 items-center justify-center whitespace-nowrap rounded-full border border-line-strong px-5 text-[15px] font-bold text-fg no-underline transition-transform duration-150 active:scale-[0.97] md:flex-none [@media(hover:hover)]:hover:bg-raised"
        >
          홍보 영상 만들기
        </Link>
      </nav>
    </div>
  );
}
