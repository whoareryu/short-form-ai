"use client";

import { useEffect, useRef } from "react";

/**
 * 첫 화면 미리보기 패널을 마우스 위치에 따라 ±8°만큼 기울인다. 마우스가 있는 기기에서만, 움직임 줄이기 설정이면 기울이지 않는다.
 * 바깥 칸(기울지 않음)의 위치로 계산해 --tilt-x·--tilt-y를 정하고, 안쪽 .hero-tilt가 그 값으로 돈다(globals.css).
 */
const MAX = 8;

export function HeroTilt({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ok = matchMedia("(hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)");
    let raf = 0;
    let x = 0;
    let y = 0;
    const apply = () => {
      raf = 0;
      el.style.setProperty("--tilt-x", `${(-y * MAX).toFixed(2)}deg`);
      el.style.setProperty("--tilt-y", `${(x * MAX).toFixed(2)}deg`);
    };
    const queue = () => {
      if (!raf) raf = requestAnimationFrame(apply);
    };
    const move = (e: PointerEvent) => {
      if (!ok.matches || e.pointerType !== "mouse") return;
      const r = el.getBoundingClientRect();
      x = ((e.clientX - r.left) / r.width) * 2 - 1;
      y = ((e.clientY - r.top) / r.height) * 2 - 1;
      queue();
    };
    const leave = () => {
      x = 0;
      y = 0;
      queue();
    };
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerleave", leave);
    return () => {
      el.removeEventListener("pointermove", move);
      el.removeEventListener("pointerleave", leave);
      cancelAnimationFrame(raf);
    };
  }, []);

  return (
    <div ref={ref} className="[perspective:1400px]">
      <div className={`hero-tilt ${className}`}>{children}</div>
    </div>
  );
}
