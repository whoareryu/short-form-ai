"use client";

import { useEffect, useRef, useState } from "react";
import { BADGES, type Clip } from "@/components/landing/media";
import { Tilt } from "@/components/landing/Tilt";

/**
 * "CutPick이 실제로 만든 영상" 카드 한 장: 어두운 9:16 미리보기(배지, 길이) 아래에 제목과 출처.
 * 재생 규칙:
 * - 마우스가 있는 기기: 포스터로 멈춰 있다가 카드에 올리면 재생, 떠나면 멈춘다.
 * - 마우스가 없는 기기: 화면에 보일 때 재생한다(지금까지와 같다).
 * - 움직임 줄이기 설정: 저절로 틀지 않는다.
 * - 어느 경우든 미리보기를 누르면(키보드 Enter·Space 포함) 재생과 멈춤이 바뀐다. 누른 상태는 마우스가 떠날 때까지(터치는 다시 누를 때까지) 지킨다.
 * 3D(2026-12-17 지시서): 마우스를 올리거나 키보드로 포커스하면 카드가 8px 떠오르며 18px 앞으로 나오고 포인터 쪽으로 최대 7deg 기운다(Tilt card).
 * 그때 재생 표시가 노랗게 커지고(튀는 이징), 영상은 카드 안에서 살짝 확대된다.
 */
export function GalleryCard({ clip, origin }: { clip: Clip; origin: string }) {
  const video = useRef<HTMLVideoElement>(null);
  const [hover, setHover] = useState(false);
  // null: 규칙대로, "play"·"stop": 사람이 누른 상태
  const [pick, setPick] = useState<"play" | "stop" | null>(null);
  const [playing, setPlaying] = useState(false);

  useEffect(() => {
    const v = video.current;
    if (!v) return;
    const reduce = matchMedia("(prefers-reduced-motion: reduce)");
    const fine = matchMedia("(hover: hover) and (pointer: fine)");
    let visible = false;
    const sync = () => {
      const auto = !reduce.matches && (fine.matches ? hover : visible);
      if (pick === "play" || (pick === null && auto)) v.play().catch(() => {});
      else v.pause();
    };
    const io = new IntersectionObserver(
      ([e]) => {
        visible = e.isIntersecting;
        sync();
      },
      { threshold: 0.25 },
    );
    io.observe(v);
    reduce.addEventListener("change", sync);
    fine.addEventListener("change", sync);
    return () => {
      io.disconnect();
      reduce.removeEventListener("change", sync);
      fine.removeEventListener("change", sync);
    };
  }, [hover, pick]);

  const badges = BADGES[clip.kind];
  return (
    <article className="h-full">
    <Tilt className="h-full rounded-2xl" bodyClassName="deck flex h-full flex-col overflow-hidden border border-white/10 shadow-[0_1px_2px_rgb(15_23_42/0.08),0_12px_28px_-18px_rgb(15_23_42/0.4)]">
      <button
        type="button"
        aria-label={`${clip.title} 미리보기 ${playing ? "멈추기" : "재생"}`}
        onPointerEnter={(e) => e.pointerType === "mouse" && setHover(true)}
        onPointerLeave={(e) => {
          if (e.pointerType !== "mouse") return;
          setHover(false);
          setPick(null);
        }}
        onClick={() => setPick(playing ? "stop" : "play")}
        className="group relative block aspect-[9/16] w-full overflow-hidden bg-media [-webkit-tap-highlight-color:transparent] focus-visible:outline-offset-[-3px] focus-visible:outline-white"
      >
        <video
          ref={video}
          aria-hidden="true"
          tabIndex={-1}
          muted
          loop
          playsInline
          preload="none"
          poster={`/landing/${clip.name}.jpg`}
          width={540}
          height={960}
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          className="hot-zoom absolute inset-0 size-full object-cover"
        >
          <source src={`/landing/${clip.name}.webm`} type="video/webm" />
          <source src={`/landing/${clip.name}.mp4`} type="video/mp4" />
        </video>
        <span className="pointer-events-none absolute inset-x-0 top-0 flex flex-wrap gap-1 p-2 md:p-2.5">
          {badges.map((b, i) => (
            <span
              key={b}
              className={`rounded-md px-1.5 py-1 text-[11px] font-bold leading-none md:text-xs ${i === 0 ? "bg-accent text-accent-ink" : "bg-black/60 text-white backdrop-blur-sm"}`}
            >
              {b}
            </span>
          ))}
        </span>
        <span className="pointer-events-none absolute bottom-2 right-2 rounded-md bg-black/60 px-1.5 py-1 font-mono text-[11px] leading-none tabular-nums text-white backdrop-blur-sm md:bottom-2.5 md:right-2.5 md:text-xs">
          {clip.length}
        </span>
        {/* 멈춰 있을 때만 보이는 재생 표시. 재생이 시작되면 사라진다. */}
        <span
          aria-hidden="true"
          className={`pointer-events-none absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 transition-[opacity,scale] duration-200 ease-[cubic-bezier(0.23,1,0.32,1)] ${playing ? "scale-90 opacity-0" : "opacity-100"}`}
        >
          <span className="hot-pop hot-accent grid size-11 place-items-center rounded-full bg-black/45 text-white ring-1 ring-white/25 backdrop-blur-sm">
          <svg viewBox="0 0 16 16" className="ml-0.5 size-4 fill-current">
            <path d="M4 2.6v10.8a.6.6 0 0 0 .9.5l8.6-5.4a.6.6 0 0 0 0-1L4.9 2.1a.6.6 0 0 0-.9.5Z" />
          </svg>
          </span>
        </span>
      </button>
      <div className="flex flex-1 flex-col gap-1.5 px-3 pb-3.5 pt-3 md:px-4 md:pb-4">
        <h3 className="m-0 line-clamp-2 text-[14px] font-semibold leading-[1.4] tracking-[-0.01em] text-fg md:text-[15px]">{clip.title}</h3>
        <p className="m-0 mt-auto truncate text-[12px] text-fg-subtle md:text-[13px]">{origin}</p>
      </div>
    </Tilt>
    </article>
  );
}
