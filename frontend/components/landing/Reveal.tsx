"use client";

import { useEffect, useRef, type ReactNode } from "react";

/**
 * 스크롤해서 화면에 들어올 때 한 번 나타난다(globals.css의 [data-reveal]).
 * 서버 HTML에서는 보이는 상태라 자바스크립트가 늦거나 없어도 내용이 가려지지 않는다.
 * 처음 확인했을 때 이미 화면 안이면 그대로 두고, 아래에 있으면 숨겼다가 들어올 때 보여 준다. 숨긴 동안 안쪽 그림은 멈춘다.
 */
export function Reveal({ children, className = "", delay = 0 }: { children: ReactNode; className?: string; delay?: number }) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    let first = true;
    const io = new IntersectionObserver(
      ([e]) => {
        if (e.isIntersecting) {
          if (!first) el.dataset.reveal = "in";
          io.disconnect();
        } else if (first) el.dataset.reveal = "wait";
        first = false;
      },
      { rootMargin: "0px 0px -12% 0px" },
    );
    io.observe(el);
    return () => io.disconnect();
  }, []);

  return (
    <div ref={ref} className={className} style={delay ? { transitionDelay: `${delay}ms` } : undefined}>
      {children}
    </div>
  );
}
