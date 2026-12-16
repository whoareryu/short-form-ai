"use client";

import { useEffect, useRef, type ReactNode } from "react";

/**
 * 안쪽 설명 그림(IntroStage·FaceStage, 한 번만 재생)이 화면에 들어올 때 처음부터 재생하게 한다(globals.css의 [data-play]).
 * 서버 HTML부터 멈춘 상태(wait)로 그려, 화면 밖에서 미리 재생돼 앞부분을 놓치는 일이 없다. 묶음 자체는 움직이지 않는다.
 * 자바스크립트가 없으면 noscript 스타일이 멈춤을 풀어 그림이 그대로 재생된다.
 */
export function PlayInView({ children, className = "" }: { children: ReactNode; className?: string }) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const io = new IntersectionObserver(
      ([e]) => {
        if (!e.isIntersecting) return;
        el.dataset.play = "in";
        io.disconnect();
      },
      { rootMargin: "0px 0px -12% 0px" },
    );
    io.observe(el);
    return () => io.disconnect();
  }, []);

  return (
    <div ref={ref} data-play="wait" className={className}>
      <noscript>
        <style>{`[data-play="wait"] * { animation-play-state: running !important; }`}</style>
      </noscript>
      {children}
    </div>
  );
}
