"use client";

import { useEffect, useRef, type ReactNode } from "react";

/**
 * 안쪽 설명 그림(IntroStage·FaceStage, 한 번만 재생)이 화면에 들어올 때 시작하게 한다(globals.css의 [data-play]).
 * 묶음 자체는 움직이지 않는다. 서버 HTML에서는 그대로 재생되는 상태라 자바스크립트가 늦거나 없어도 그림이 가려지지 않는다.
 * 처음 확인했을 때 이미 화면 안이면 그대로 두고, 아래에 있으면 멈췄다가 들어올 때 이어서 재생한다.
 */
export function PlayInView({ children, className = "" }: { children: ReactNode; className?: string }) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    let first = true;
    const io = new IntersectionObserver(
      ([e]) => {
        if (e.isIntersecting) {
          if (!first) el.dataset.play = "in";
          io.disconnect();
        } else if (first) el.dataset.play = "wait";
        first = false;
      },
      { rootMargin: "0px 0px -12% 0px" },
    );
    io.observe(el);
    return () => io.disconnect();
  }, []);

  return (
    <div ref={ref} className={className}>
      {children}
    </div>
  );
}
