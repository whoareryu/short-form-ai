"use client";

import { useRef, useState } from "react";
import { TimelineTrack } from "@/components/Timeline";
import type { Short } from "@/contracts/editing";
import { clock, clock2 } from "@/lib/format";

/**
 * 결과 카드: 9:16 모니터(자동 재생 없음), 스타일·길이, 제목, 원본에서 가져온 구간 막대, 다운로드.
 * sourceDuration(원본 길이)을 모르면 막대를 숨기고 "원본 01:20–01:50" 글자만 남긴다. 640px 이하에서는 5c 모바일 카드.
 */
export function ShortCard({
  short,
  sourceDuration,
  promo = false,
  onDownload,
}: {
  short: Short;
  sourceDuration: number | null;
  /** 사진 홍보 영상: 원본 영상이 없어 자막 스타일과 원본 구간을 숨긴다. */
  promo?: boolean;
  onDownload: () => void;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [playing, setPlaying] = useState(false);
  const [progress, setProgress] = useState(0);
  const full = short.style === "full_subtitle";
  const cuts = short.cuts?.length ? short.cuts : [{ start: short.start, end: short.end }];
  const length = cuts.reduce((sum, c) => sum + (c.end - c.start), 0);

  const toggle = () => {
    const v = videoRef.current;
    if (!v) return;
    if (v.paused) void v.play();
    else v.pause();
  };

  return (
    <div className="flex w-[272px] flex-none snap-start flex-col gap-3 md:w-[266px] md:gap-4">
      <div className="relative aspect-[9/16] overflow-hidden rounded-[10px] bg-media shadow-[0_18px_36px_-22px_rgb(22_23_26/0.5)]">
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
        <div className="absolute inset-x-3 top-3 flex items-center justify-between">
          {promo ? (
            <span />
          ) : (
            <span className="flex items-center gap-1.5 rounded-md bg-black/55 px-2 py-1 text-[13px] font-semibold text-white">
              <span aria-hidden="true" className={`size-1.5 rounded-full ${full ? "bg-cobalt-hi" : "bg-white/70"}`} />
              {full ? "풀자막" : "하이라이트"}
            </span>
          )}
          <span className="rounded-md bg-black/55 px-2 py-1 font-mono text-xs tabular-nums text-white">{clock(length)}</span>
        </div>
        <div className="pointer-events-none absolute inset-0 grid place-items-center">
          <button
            type="button"
            onClick={toggle}
            disabled={!short.download_url}
            aria-label={`${short.title} ${playing ? "일시정지" : "재생"}`}
            className="pointer-events-auto grid size-14 place-items-center rounded-full border border-white/25 bg-black/50 text-base text-white transition-transform active:scale-95 md:size-[60px] md:text-[17px]"
          >
            <span aria-hidden="true">{playing ? "❚❚" : "▶"}</span>
          </button>
        </div>
        {playing && (
          <div className="absolute inset-x-0 bottom-0 h-[3px] bg-white/20">
            <div className="h-full bg-accent-text" style={{ width: `${progress * 100}%` }} />
          </div>
        )}
      </div>

      <div className="flex items-center justify-between gap-2.5 md:flex-col md:items-stretch md:gap-3">
        <div className="flex min-w-0 flex-col gap-1.5">
          <span className="text-base font-bold leading-[1.3] md:text-[17px] md:leading-[1.35] md:tracking-[-0.01em]">{short.title}</span>
          {sourceDuration !== null && (
            <TimelineTrack duration={sourceDuration} ranges={cuts.map((c) => ({ start: c.start, end: c.end, tone: "pick" as const }))} className="h-2" />
          )}
          {!promo && (
            <span className="font-mono text-xs tabular-nums text-fg-subtle">
              {cuts.length > 1 ? `원본 ${cuts.length}구간` : `원본 ${clock2(cuts[0].start)}–${clock2(cuts[0].end)}`}
            </span>
          )}
        </div>
        <button
          type="button"
          onClick={onDownload}
          disabled={!short.download_url}
          aria-label={`${short.title} 다운로드`}
          className="grid size-11 flex-none place-items-center rounded-[10px] border border-line-strong bg-white text-base [@media(hover:hover)]:hover:bg-raised disabled:opacity-40 md:flex md:h-11 md:w-auto md:items-center md:justify-center md:gap-2 md:text-sm md:font-semibold"
        >
          <span aria-hidden="true">↓</span>
          <span className="hidden md:inline">다운로드</span>
        </button>
      </div>
    </div>
  );
}
