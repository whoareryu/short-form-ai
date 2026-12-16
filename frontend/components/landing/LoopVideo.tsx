"use client";

import { useEffect, useRef } from "react";

/**
 * 무음 반복 미리보기. 화면에 보일 때만 재생하고 벗어나면 멈춘다. 움직임 줄이기 설정이면 재생하지 않아 포스터가 보인다.
 * 포스터와 width/height(9:16)로 자리를 먼저 잡아 레이아웃이 흔들리지 않는다. 장식이라 화면 읽기 도구에는 숨기고 옆 글이 뜻을 전한다.
 */
export function LoopVideo({ name, className = "", eager = false }: { name: string; className?: string; eager?: boolean }) {
  const ref = useRef<HTMLVideoElement>(null);

  useEffect(() => {
    const v = ref.current;
    if (!v) return;
    const reduce = matchMedia("(prefers-reduced-motion: reduce)");
    let visible = false;
    const sync = () => {
      if (visible && !reduce.matches) v.play().catch(() => {});
      else v.pause();
    };
    const io = new IntersectionObserver(
      ([e]) => {
        visible = e.isIntersecting;
        sync();
      },
      { threshold: 0.1 },
    );
    io.observe(v);
    reduce.addEventListener("change", sync);
    return () => {
      io.disconnect();
      reduce.removeEventListener("change", sync);
    };
  }, []);

  return (
    <video
      ref={ref}
      aria-hidden="true"
      tabIndex={-1}
      muted
      loop
      playsInline
      preload={eager ? "auto" : "none"}
      poster={`/landing/${name}.jpg`}
      width={540}
      height={960}
      className={`block aspect-[9/16] w-full bg-media object-cover ${className}`}
    >
      <source src={`/landing/${name}.webm`} type="video/webm" />
      <source src={`/landing/${name}.mp4`} type="video/mp4" />
    </video>
  );
}
