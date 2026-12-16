"use client";

import type { RefObject } from "react";
import { TimelineTrack, type TimelineRange } from "@/components/Timeline";
import { clock2, timecode } from "@/lib/format";

type Props = {
  videoRef: RefObject<HTMLVideoElement | null>;
  src: string | null;
  currentTime: number;
  duration: number;
  playing: boolean;
  /** 지금 시간에 걸린 문장(수정한 텍스트). 없으면 오버레이를 숨긴다. */
  caption: string | null;
  /** 문장마다 구간 하나(지금 문장 active, 고친 문장 edited, 나머지 plain). */
  ranges: TimelineRange[];
  onTime: (t: number) => void;
  onDuration: (d: number) => void;
  onPlaying: (p: boolean) => void;
  /** 영상을 못 읽었을 때(서명 주소 만료 등). */
  onError: () => void;
};

const SEEK_STEP = 5;

/** 자막 검토 플레이어: 16:9 원본(모니터), 현재 문장 오버레이, 재생 버튼·시간, 문장 구간이 있는 편집기 타임라인. 자동 재생하지 않는다. */
export function TranscriptPlayer({ videoRef, src, currentTime, duration, playing, caption, ranges, onTime, onDuration, onPlaying, onError }: Props) {
  const seek = (t: number) => {
    const v = videoRef.current;
    const clamped = Math.max(0, Math.min(duration || t, t));
    if (v) v.currentTime = clamped;
    onTime(clamped);
  };

  const toggle = () => {
    const v = videoRef.current;
    if (!v) return;
    if (v.paused) void v.play();
    else v.pause();
  };

  return (
    <>
      <div className="relative aspect-video overflow-hidden rounded-[10px] bg-media shadow-[0_18px_40px_-24px_rgb(16_24_64/0.5)]">
        {src ? (
          <video
            ref={videoRef}
            src={src}
            preload="metadata"
            playsInline
            aria-label="원본 영상"
            className="absolute inset-0 size-full object-contain"
            onTimeUpdate={(e) => onTime(e.currentTarget.currentTime)}
            onSeeked={(e) => onTime(e.currentTarget.currentTime)}
            onLoadedMetadata={(e) => Number.isFinite(e.currentTarget.duration) && onDuration(e.currentTarget.duration)}
            onPlay={() => onPlaying(true)}
            onPause={() => onPlaying(false)}
            onError={onError}
          />
        ) : (
          <span className="absolute left-4 top-4 font-mono text-[11px] text-white/60">원본 영상 · 16:9</span>
        )}
        {caption && (
          <div className="pointer-events-none absolute inset-x-0 bottom-7 flex justify-center px-10">
            <span className="rounded-sm bg-black/62 px-3.5 py-2 text-center text-[21px] font-semibold leading-[1.4] text-white">{caption}</span>
          </div>
        )}
      </div>

      <div className="glass flex flex-col gap-3 rounded-[12px] p-4 md:p-5">
        <div className="flex items-center gap-4">
          <button
            type="button"
            onClick={toggle}
            disabled={!src}
            aria-label={playing ? "일시정지" : "재생"}
            className="grid size-10 place-items-center rounded-full bg-accent text-[13px] text-accent-ink transition-transform active:scale-95 disabled:opacity-40"
          >
            <span aria-hidden="true">{playing ? "❚❚" : "▶"}</span>
          </button>
          <span className="font-mono text-sm tabular-nums">
            <span className="text-brand-text">{timecode(currentTime)}</span>
            <span className="text-fg-subtle"> / {timecode(duration)}</span>
          </span>
        </div>

        <div
          role="slider"
          tabIndex={0}
          aria-label="재생 위치"
          aria-valuemin={0}
          aria-valuemax={Math.round(duration)}
          aria-valuenow={Math.round(currentTime)}
          aria-valuetext={`${timecode(currentTime)} / ${timecode(duration)}`}
          onClick={(e) => {
            const r = e.currentTarget.getBoundingClientRect();
            seek(((e.clientX - r.left) / r.width) * duration);
          }}
          onKeyDown={(e) => {
            if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
              e.preventDefault();
              seek(currentTime + (e.key === "ArrowRight" ? SEEK_STEP : -SEEK_STEP));
            }
          }}
          className="cursor-pointer rounded-sm py-1.5"
        >
          <TimelineTrack duration={duration} ranges={ranges} playhead={currentTime} className="h-8" />
        </div>
        <div aria-hidden="true" className="flex justify-between font-mono text-[11px] tabular-nums text-fg-subtle">
          {[0, 0.25, 0.5, 0.75, 1].map((f) => (
            <span key={f}>{clock2(duration * f)}</span>
          ))}
        </div>
      </div>
    </>
  );
}
