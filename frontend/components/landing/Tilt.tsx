"use client";

import { useEffect, useRef, type ReactNode } from "react";

/**
 * 첫 화면 3D 움직임의 공용 훅과 래퍼(2026-12-17 사용자 지시서).
 * JS는 정규화한 값만 CSS 변수로 쓴다: --px·--py(포인터 위치 -1~1), --h(호버·포커스 0~1), --sy(스크롤 0~1).
 * 각도·이동량·그림자 세기는 모두 globals.css의 움직임 토큰(--motion 배수 포함)에 있다. React state를 다시 그리지 않는다.
 * - 마우스 기울기는 (hover: hover) and (pointer: fine)에서만, 키보드 포커스(:focus-visible)는 어느 기기든 --h만 올린다.
 * - 움직이는 동안만 data-tilting을 달아 will-change를 켜고, 멈추면 뗀다. 화면 밖이면 rAF를 멈춘다.
 * - 움직임 줄이기 설정이면 아무것도 하지 않는다(정지 자세).
 */
type Opts = {
  /** 포인터를 읽을 영역: 자기 자신 또는 가장 가까운 <section> */
  area?: "self" | "section";
  /** 스크롤에 따라 --sy를 0~1로 쓴다(영역이 화면 위로 지나간 비율) */
  scroll?: boolean;
};

const clamp = (v: number, a = -1, b = 1) => Math.min(b, Math.max(a, v));

export function useTilt<T extends HTMLElement>({ area = "self", scroll = false }: Opts = {}) {
  const ref = useRef<T>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const reduce = matchMedia("(prefers-reduced-motion: reduce)");
    const fine = matchMedia("(hover: hover) and (pointer: fine)");
    const zone: HTMLElement = (area === "section" && el.closest("section")) || el;
    // 목표값(t*)과 지금 값(c*). 매 프레임 지금 값이 목표값을 따라간다(지수 감쇠, 프레임 간격 보정).
    let tx = 0, ty = 0, th = 0, ts = 0;
    let cx = 0, cy = 0, ch = 0, cs = 0;
    let hovering = false;
    let visible = true;
    let raf = 0;
    let last = 0;

    const write = () => {
      const s = el.style;
      s.setProperty("--px", cx.toFixed(4));
      s.setProperty("--py", cy.toFixed(4));
      s.setProperty("--h", ch.toFixed(4));
      if (scroll) s.setProperty("--sy", cs.toFixed(4));
    };
    const tick = (now: number) => {
      const dt = last ? Math.min(64, now - last) : 16.7;
      last = now;
      const k = 1 - Math.pow(1 - 0.14, dt / 16.7);
      cx += (tx - cx) * k;
      cy += (ty - cy) * k;
      ch += (th - ch) * k;
      cs += (ts - cs) * k;
      const done = Math.abs(tx - cx) + Math.abs(ty - cy) + Math.abs(th - ch) + Math.abs(ts - cs) < 0.002;
      if (done) {
        cx = tx; cy = ty; ch = th; cs = ts;
      }
      write();
      if (done || !visible) {
        raf = 0;
        last = 0;
        if (done) delete el.dataset.tilting;
        return;
      }
      raf = requestAnimationFrame(tick);
    };
    const kick = () => {
      if (raf || !visible || reduce.matches) return;
      el.dataset.tilting = "";
      raf = requestAnimationFrame(tick);
    };

    const onMove = (e: PointerEvent) => {
      if (e.pointerType !== "mouse" || !fine.matches || reduce.matches) return;
      const r = zone.getBoundingClientRect();
      tx = clamp(((e.clientX - r.left) / r.width) * 2 - 1);
      ty = clamp(((e.clientY - r.top) / r.height) * 2 - 1);
      hovering = true;
      th = 1;
      kick();
    };
    const onLeave = (e: PointerEvent) => {
      if (e.pointerType !== "mouse") return;
      hovering = false;
      tx = ty = 0;
      th = el.querySelector(":focus-visible") ? 1 : 0;
      kick();
    };
    // 키보드 포커스: 호버와 같은 떠오름(--h)만 준다. 기울기 방향은 가운데.
    const onFocus = () => {
      if (hovering) return;
      th = el.querySelector(":focus-visible") ? 1 : 0;
      kick();
    };
    const onScroll = () => {
      if (!fine.matches || reduce.matches) return;
      const r = zone.getBoundingClientRect();
      ts = clamp(-r.top / r.height, 0, 1);
      kick();
    };
    const onReduce = () => {
      if (!reduce.matches) return;
      cancelAnimationFrame(raf);
      raf = 0;
      tx = ty = th = ts = cx = cy = ch = cs = 0;
      write();
      delete el.dataset.tilting;
    };
    const io = new IntersectionObserver(([e]) => {
      visible = e.isIntersecting;
      if (visible) kick();
    });

    zone.addEventListener("pointermove", onMove);
    zone.addEventListener("pointerleave", onLeave);
    el.addEventListener("focusin", onFocus);
    const onBlur = () => requestAnimationFrame(onFocus);
    el.addEventListener("focusout", onBlur);
    if (scroll) window.addEventListener("scroll", onScroll, { passive: true });
    reduce.addEventListener("change", onReduce);
    io.observe(el);
    return () => {
      cancelAnimationFrame(raf);
      io.disconnect();
      zone.removeEventListener("pointermove", onMove);
      zone.removeEventListener("pointerleave", onLeave);
      el.removeEventListener("focusin", onFocus);
      el.removeEventListener("focusout", onBlur);
      if (scroll) window.removeEventListener("scroll", onScroll);
      reduce.removeEventListener("change", onReduce);
    };
  }, [area, scroll]);

  return ref;
}

/**
 * 기울어지는 카드 틀: 바깥(.tilt, 원근)은 움직이지 않아 포인터 좌표가 흔들리지 않고, 안(.tilt-body)만 기운다.
 * 그림자(.tilt-shadow)는 바깥에, 빛 반사(.tilt-glare)는 안쪽 맨 위에 둔다. 둘 다 transform·opacity만 바뀐다.
 * kind: card(호버하면 떠오르며 기욺), hero(처음부터 비스듬히 떠 있고 포인터를 따라 돎), stage(설명 그림 판, 작게 기욺).
 */
export function Tilt({
  children,
  kind = "card",
  className = "",
  bodyClassName = "",
  area,
  scroll,
}: {
  children: ReactNode;
  kind?: "card" | "hero" | "stage";
  className?: string;
  bodyClassName?: string;
  area?: Opts["area"];
  scroll?: boolean;
}) {
  const ref = useTilt<HTMLDivElement>({ area, scroll });
  return (
    <div ref={ref} className={`tilt tilt--${kind} ${className}`}>
      <span aria-hidden="true" className="tilt-shadow" />
      <div className={`tilt-body ${bodyClassName}`}>
        {children}
        <span aria-hidden="true" className="tilt-glare" />
      </div>
    </div>
  );
}

/**
 * 화면에 들어올 때 한 번 움직이는 그림(미니 위젯, 설명 그림, 갤러리 카드 줄).
 * data-reveal: 처음부터 보이면 "done"(움직이지 않음), 아래에 있으면 "armed"(시작 자세로 숨김) → 들어오면 "in"(한 번 재생).
 * 마우스가 있는 기기에서 포인터를 올리면 안의 애니메이션을 처음부터 다시 튼다. 움직임 줄이기 설정이면 아무것도 하지 않는다.
 */
export function Reveal({
  children,
  className = "",
  replay = true,
  threshold = 0.35,
  as: Tag = "div",
}: {
  children: ReactNode;
  className?: string;
  replay?: boolean;
  threshold?: number;
  as?: "div" | "ul";
}) {
  const ref = useRef<HTMLElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const fine = matchMedia("(hover: hover) and (pointer: fine)");
    let first = true;
    const io = new IntersectionObserver(
      ([e]) => {
        if (first) {
          first = false;
          el.dataset.reveal = e.isIntersecting ? "done" : "armed";
          return;
        }
        if (e.isIntersecting && el.dataset.reveal === "armed") {
          el.dataset.reveal = "in";
          io.disconnect();
        }
      },
      { threshold },
    );
    io.observe(el);
    const onEnter = (e: PointerEvent) => {
      if (!replay || e.pointerType !== "mouse" || !fine.matches) return;
      if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
      if (el.dataset.reveal !== "in") {
        el.dataset.reveal = "in";
        return;
      }
      for (const a of el.getAnimations({ subtree: true })) {
        // 카드 자체의 등장(rvCard)은 다시 틀지 않는다(카드가 사라졌다 나타나지 않게).
        if (a instanceof CSSAnimation && a.animationName !== "rvCard") {
          a.cancel();
          a.play();
        }
      }
    };
    // 카드 전체에 올려도 다시 틀도록 가장 가까운 기울기 틀(있으면)에서 듣는다.
    const zone: HTMLElement = el.closest(".tilt") ?? el;
    zone.addEventListener("pointerenter", onEnter);
    return () => {
      io.disconnect();
      zone.removeEventListener("pointerenter", onEnter);
    };
  }, [replay, threshold]);

  return (
    <Tag ref={ref as never} className={className}>
      {children}
    </Tag>
  );
}
