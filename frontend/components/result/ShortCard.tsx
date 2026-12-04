"use client";

import { useRef, useState } from "react";
import type { Short } from "@/contracts/editing";
import { clock, clock2 } from "@/lib/format";

const HUES = [40, 220, 20, 190, 280];

/** 결과 카드: 9:16 미리보기(자동 재생 없음), 스타일 뱃지·길이, 제목·원본 구간, 다운로드. 640px 이하에서는 5c 모바일 카드. */
export function ShortCard({ short, onDownload }: { short: Short; onDownload: () => void }) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [playing, setPlaying] = useState(false);
  const [progress, setProgress] = useState(0);
  const full = short.style === "full_subtitle";
  const h = HUES[(short.index - 1 + HUES.length) % HUES.length];

  const toggle = () => {
    const v = videoRef.current;
    if (!v) return;
    if (v.paused) void v.play();
    else v.pause();
  };

  return (
    <div className="flex w-[272px] flex-none snap-start flex-col gap-3 rounded-card border border-line bg-surface p-2.5 md:w-[266px] md:gap-4">
      <div
        className="relative aspect-[9/16] overflow-hidden rounded-2xl"
        style={{
          background: `radial-gradient(120% 80% at 50% 25%, oklch(0.42 0.05 ${h}) 0%, oklch(0.2 0.02 ${h}) 65%, #151412 100%)`,
        }}
      >
        {short.download_url && (
          <video
            ref={videoRef}
            src={short.download_url}
            preload="metadata"
            playsInline
            aria-label={`${short.title} 미리보기`}
            className="absolute inset-0 size-full object-cover"
            onPlay={() => setPlaying(true)}
            onPause={() => setPlaying(false)}
            onTimeUpdate={(e) => {
              const v = e.currentTarget;
              setProgress(v.duration ? v.currentTime / v.duration : 0);
            }}
          />
        )}
        <div className="absolute inset-x-3 top-3 flex items-center justify-between md:inset-x-3.5 md:top-3.5">
          <span
            className={`rounded-full border px-2.5 py-[5px] text-xs font-bold ${full ? "border-accent bg-accent text-accent-ink" : "border-white/60 bg-[rgba(18,17,16,0.6)] text-white"}`}
          >
            {full ? "풀자막" : "하이라이트"}
          </span>
          <span className="rounded-lg bg-black/50 px-2 py-1 font-mono text-xs text-white">{clock(short.end - short.start)}</span>
        </div>
        <div className="pointer-events-none absolute inset-0 grid place-items-center">
          <button
            type="button"
            onClick={toggle}
            disabled={!short.download_url}
            aria-label={`${short.title} ${playing ? "일시정지" : "재생"}`}
            className="pointer-events-auto grid size-14 place-items-center rounded-full border border-white/22 bg-[rgba(18,17,16,0.5)] text-base text-white backdrop-blur-[8px] md:size-[60px] md:text-[17px]"
          >
            <span aria-hidden="true">{playing ? "❚❚" : "▶"}</span>
          </button>
        </div>
        {playing && (
          <div className="absolute inset-x-3.5 bottom-4 h-[3px] overflow-hidden rounded-full bg-white/20">
            <div className="h-full bg-accent" style={{ width: `${progress * 100}%` }} />
          </div>
        )}
      </div>

      <div className="flex items-center justify-between gap-2.5 px-1.5 pb-1.5 md:flex-col md:items-stretch md:gap-4">
        <div className="flex min-w-0 flex-col gap-1 md:gap-1.5">
          <span className="text-base font-bold leading-[1.3] md:text-[17px] md:leading-[1.35] md:tracking-[-0.01em]">{short.title}</span>
          <span className="font-mono text-[11px] text-fg-subtle md:text-xs">
            원본 {clock2(short.start)}–{clock2(short.end)}
          </span>
        </div>
        <button
          type="button"
          onClick={onDownload}
          disabled={!short.download_url}
          aria-label={`${short.title} 다운로드`}
          className="grid size-11 flex-none place-items-center rounded-xl border border-line-strong bg-surface text-base hover:bg-raised disabled:opacity-40 md:flex md:h-11 md:w-auto md:items-center md:justify-center md:gap-2 md:border-line-strong md:text-sm md:font-semibold"
        >
          <span aria-hidden="true">↓</span>
          <span className="hidden md:inline">다운로드</span>
        </button>
      </div>
    </div>
  );
}
