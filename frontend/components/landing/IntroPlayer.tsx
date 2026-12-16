"use client";

import { useEffect, useRef } from "react";

/**
 * 첫 화면 브랜드 인트로(7초, 무음, public/landing/intro.*). 화면 전체를 덮는 스플래시로 튼다. 상태는 <html data-intro>에 둔다("play" 재생 중, "done" 끝남).
 * 처음 온 사람에게만 저절로 한 번 튼다(INTRO_INIT이 그리기 전에 정해 깜빡이지 않는다). 본 적이 있거나 움직임 줄이기 설정이면 틀지 않고,
 * 미리보기 패널의 "인트로 다시 보기"로 언제든 다시 본다. 건너뛰기 단추·Esc로 끝낸다. 보이기·숨기기·스크롤 막기는 globals.css의 intro-* 규칙이 한다.
 */
const SEEN_KEY = "cutpick.introSeen";
const VIDEO_ID = "intro-video";
const SKIP_ID = "intro-skip";

/**
 * LandingScreen이 <script>로 넣는다. JS가 없으면 data-intro가 없어 스플래시는 숨는다.
 * 번들이 못 오거나 하이드레이션이 실패하면 건너뛰기가 먹지 않아 화면 전체가 덮인 채 남으므로, 6초 안에 IntroSplash가 붙지 않으면(data-intro-live 없음) 스플래시를 내린다.
 */
export const INTRO_INIT = `try{var d=document.documentElement;d.dataset.intro=localStorage.getItem("${SEEN_KEY}")||matchMedia("(prefers-reduced-motion: reduce)").matches?"done":"play";setTimeout(function(){if(d.dataset.intro==="play"&&!d.dataset.introLive)d.dataset.intro="done"},6000)}catch(e){}`;

const root = () => document.documentElement;
const video = () => document.getElementById(VIDEO_ID) as HTMLVideoElement | null;
const playing = () => root().dataset.intro === "play";

function finish() {
  if (!playing()) return;
  try {
    localStorage.setItem(SEEN_KEY, "1");
  } catch {}
  root().dataset.intro = "done";
  video()?.pause();
  // 건너뛰기 단추가 사라지므로 초점을 "인트로 다시 보기"로 옮긴다(끝까지 본 경우도 같다). 좁은 화면에서 화면이 튀지 않게 스크롤은 두지 않는다.
  document.querySelector<HTMLElement>(".intro-replay")?.focus({ preventScroll: true });
}

function start() {
  const v = video();
  if (!v) return;
  root().dataset.intro = "play";
  v.currentTime = 0;
  // 자동 재생이 막히면(절전 모드 등) 바로 끝낸다. AbortError는 건너뛰기나 다시 틀기로 앞 재생이 끊긴 것이라 무시한다.
  v.play().catch((e: DOMException) => {
    if (e.name !== "AbortError") finish();
  });
  document.getElementById(SKIP_ID)?.focus({ preventScroll: true });
}

/** 화면 전체를 덮는 인트로 스플래시. 영상은 잘리지 않게 가운데에 최대한 크게 놓는다(배경은 영상 배경색과 같다). */
export function IntroSplash() {
  const bar = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    root().dataset.introLive = "1"; // INTRO_INIT의 안전 장치에게 스플래시가 붙었다고 알린다
    // 다른 화면에서 넘어와 INTRO_INIT이 돌지 않았으면 여기서 정한다.
    if (!root().dataset.intro) {
      let seen = true;
      try {
        seen = !!localStorage.getItem(SEEN_KEY);
      } catch {}
      root().dataset.intro = seen || matchMedia("(prefers-reduced-motion: reduce)").matches ? "done" : "play";
    }
    if (playing()) start();

    // Esc로 건너뛰고, 떠 있는 동안 Tab은 건너뛰기 단추에 머문다(뒤 화면은 덮여 있다).
    const onKey = (e: KeyboardEvent) => {
      if (!playing()) return;
      if (e.key === "Escape") finish();
      else if (e.key === "Tab") {
        e.preventDefault();
        document.getElementById(SKIP_ID)?.focus();
      }
    };
    addEventListener("keydown", onKey);

    let raf = 0;
    const tick = () => {
      const v = video();
      if (bar.current && v?.duration && playing()) bar.current.style.transform = `scaleX(${v.currentTime / v.duration})`;
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => {
      removeEventListener("keydown", onKey);
      cancelAnimationFrame(raf);
      delete root().dataset.introLive;
      // 재생 중에 화면을 떠나면 스크롤 막기를 풀고, 다시 들어올 때 새로 정한다.
      if (playing()) delete root().dataset.intro;
    };
  }, []);

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="CutPick 소개 영상"
      className="intro-splash fixed inset-0 z-[100] flex items-center justify-center bg-[#141518]"
    >
      <p className="sr-only">
        소개 영상: 긴 영상의 타임라인에서 재생 헤드가 볼 만한 구간 넷을 고르고, 고른 구간이 9:16 숏폼으로 바뀐 뒤 CutPick 로고로 끝나요.
      </p>
      <video
        id={VIDEO_ID}
        aria-hidden="true"
        tabIndex={-1}
        muted
        playsInline
        preload="none"
        poster="/landing/intro.jpg"
        width={1500}
        height={1200}
        onEnded={finish}
        className="block h-full w-full object-contain"
      >
        <source src="/landing/intro.webm" type="video/webm" />
        <source src="/landing/intro.mp4" type="video/mp4" />
      </video>
      <button
        id={SKIP_ID}
        type="button"
        onClick={finish}
        className="absolute bottom-6 right-5 inline-flex h-11 items-center gap-2 rounded-md border border-white/25 bg-white/[0.06] px-4 text-[14px] font-semibold text-white backdrop-blur-sm transition-[transform,background-color] duration-150 ease-[cubic-bezier(0.23,1,0.32,1)] focus-visible:outline-[#f2c14e] active:scale-[0.97] md:bottom-8 md:right-8 [@media(hover:hover)]:hover:bg-white/[0.14]"
      >
        건너뛰기
        <kbd aria-hidden="true" className="hidden rounded-[3px] border border-white/20 px-1.5 py-0.5 font-mono text-[11px] font-normal leading-none text-white/60 md:inline">
          Esc
        </kbd>
      </button>
      <span aria-hidden="true" className="absolute inset-x-0 bottom-0 h-1 bg-white/10">
        <span ref={bar} className="block h-full origin-left scale-x-0 bg-[#f2c14e]" />
      </span>
    </div>
  );
}

/** 미리보기 패널 위 "인트로 다시 보기": 스플래시를 다시 띄워 처음부터 튼다. */
export function IntroReplay() {
  return (
    <button
      type="button"
      className="intro-replay inline-flex h-9 items-center gap-1.5 rounded-md border border-line-strong px-3 text-[13px] font-semibold text-fg transition-[transform,background-color] duration-150 ease-[cubic-bezier(0.23,1,0.32,1)] active:scale-[0.97] [@media(hover:hover)]:hover:bg-raised"
      onClick={start}
    >
      <span aria-hidden="true" className="size-0 border-y-[5px] border-l-[8px] border-y-transparent border-l-accent-text" />
      인트로 다시 보기
    </button>
  );
}
