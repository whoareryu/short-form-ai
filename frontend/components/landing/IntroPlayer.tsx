"use client";

import { useEffect, useRef } from "react";

/**
 * 첫 화면 브랜드 인트로(7초, 무음, public/landing/intro.*). 상태는 <html data-intro>에 둔다("play" 재생 중, "done" 끝남).
 * 처음 온 사람에게만 저절로 한 번 튼다(INTRO_INIT이 그리기 전에 정해 깜빡이지 않는다). 본 적이 있거나 움직임 줄이기 설정이면 틀지 않고,
 * "인트로 다시 보기"로 언제든 다시 본다. 재생 중에는 "건너뛰기"가 보인다. 보이기·숨기기는 globals.css의 intro-* 규칙이 한다.
 */
const SEEN_KEY = "cutpick.introSeen";
const VIDEO_ID = "intro-video";

/** LandingScreen이 <script>로 넣는다. JS가 없으면 data-intro가 없어 인트로는 숨고 카드가 보인다. */
export const INTRO_INIT = `try{var d=document.documentElement;d.dataset.intro=localStorage.getItem("${SEEN_KEY}")||matchMedia("(prefers-reduced-motion: reduce)").matches?"done":"play"}catch(e){}`;

const root = () => document.documentElement;
const video = () => document.getElementById(VIDEO_ID) as HTMLVideoElement | null;

function finish() {
  try {
    localStorage.setItem(SEEN_KEY, "1");
  } catch {}
  // 건너뛰기 단추가 사라지므로 초점을 다시 보기 단추로 옮긴다(끝까지 본 경우도 같다).
  const moveFocus = document.activeElement?.classList.contains("intro-skip");
  root().dataset.intro = "done";
  video()?.pause();
  if (moveFocus) document.querySelector<HTMLElement>(".intro-replay")?.focus();
}

function start() {
  const v = video();
  if (!v) return;
  root().dataset.intro = "play";
  v.currentTime = 0;
  v.play().catch(finish); // 자동 재생이 막히면(절전 모드 등) 바로 카드를 보여 준다
}

/** 카드 자리(5:4) 위에 겹치는 영상과 진행 막대. HeroReel의 children으로 넣는다. */
export function IntroVideo() {
  const ref = useRef<HTMLVideoElement>(null);
  const bar = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    const v = ref.current;
    if (!v) return;
    // 다른 화면에서 넘어와 INTRO_INIT이 돌지 않았으면 여기서 정한다.
    if (!root().dataset.intro) {
      let seen = true;
      try {
        seen = !!localStorage.getItem(SEEN_KEY);
      } catch {}
      root().dataset.intro = seen || matchMedia("(prefers-reduced-motion: reduce)").matches ? "done" : "play";
    }
    // 첫 재생은 화면에 반 이상 들어왔을 때 시작한다(좁은 화면에서는 아래에 있어서다). 그 전에는 포스터(워드마크)가 보인다.
    const io = new IntersectionObserver(
      ([e]) => {
        if (!e.isIntersecting) return;
        io.disconnect();
        if (root().dataset.intro === "play") start();
      },
      { threshold: 0.5 },
    );
    io.observe(v);

    let raf = 0;
    const tick = () => {
      if (bar.current && v.duration) bar.current.style.transform = `scaleX(${v.currentTime / v.duration})`;
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => {
      io.disconnect();
      cancelAnimationFrame(raf);
    };
  }, []);

  return (
    <div className="intro-layer absolute inset-0 z-10 overflow-hidden rounded-md bg-media">
      <video
        id={VIDEO_ID}
        ref={ref}
        aria-hidden="true"
        tabIndex={-1}
        muted
        playsInline
        preload="none"
        poster="/landing/intro.jpg"
        width={1500}
        height={1200}
        onEnded={finish}
        className="block h-full w-full object-cover"
      >
        <source src="/landing/intro.webm" type="video/webm" />
        <source src="/landing/intro.mp4" type="video/mp4" />
      </video>
      <span aria-hidden="true" className="absolute inset-x-0 bottom-0 h-1 bg-white/10">
        <span ref={bar} className="block h-full origin-left scale-x-0 bg-accent" />
      </span>
    </div>
  );
}

const BTN =
  "h-9 items-center gap-1.5 rounded-md border border-line-strong px-3 text-[13px] font-semibold text-fg transition-[transform,background-color] duration-150 ease-[cubic-bezier(0.23,1,0.32,1)] active:scale-[0.97] [@media(hover:hover)]:hover:bg-raised";

/** 인트로 단추: 재생 중에는 "건너뛰기", 아니면 "인트로 다시 보기". */
export function IntroControls() {
  return (
    <div className="flex items-center gap-2">
      <button
        type="button"
        className={`intro-skip hidden ${BTN}`}
        onClick={finish}
      >
        건너뛰기
        <span aria-hidden="true">›</span>
      </button>
      <button type="button" className={`intro-replay inline-flex ${BTN}`} onClick={start}>
        <span aria-hidden="true" className="size-0 border-y-[5px] border-l-[8px] border-y-transparent border-l-accent-text" />
        인트로 다시 보기
      </button>
    </div>
  );
}
