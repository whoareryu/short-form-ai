"use client";

import type { RefObject } from "react";
import { clock2, timecode } from "@/lib/format";

type Tick = { start: number; tone: "active" | "edited" | "plain" };

type Props = {
  videoRef: RefObject<HTMLVideoElement | null>;
  src: string | null;
  currentTime: number;
  duration: number;
  playing: boolean;
  /** 지금 시간에 걸린 문장(수정한 텍스트). 없으면 오버레이를 숨긴다. */
  caption: string | null;
  ticks: Tick[];
  onTime: (t: number) => void;
  onDuration: (d: number) => void;
  onPlaying: (p: boolean) => void;
};

const TICK_BG = { active: "bg-accent", edited: "bg-white/75", plain: "bg-white/35" } as const;
const SEEK_STEP = 5;

/** 자막 검토 플레이어: 16:9 원본, 현재 문장 오버레이, 재생 버튼·시간, 문장 눈금이 있는 스크러버. 자동 재생하지 않는다. */
export function TranscriptPlayer({ videoRef, src, currentTime, duration, playing, caption, ticks, onTime, onDuration, onPlaying }: Props) {
  const pct = (t: number) => (duration > 0 ? `${Math.min(100, (t / duration) * 100).toFixed(2)}%` : "0%");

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
      <div
        className="relative aspect-video overflow-hidden"
        style={{
          background:
            "repeating-linear-gradient(135deg,rgba(255,255,255,0.03) 0 1px,transparent 1px 12px),radial-gradient(120% 100% at 60% 30%,#2D2A27,#151412 70%)",
        }}
      >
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
          />
        ) : (
          <span className="absolute left-4 top-4 font-mono text-[11px] text-fg-subtle">원본 영상 · 16:9</span>
        )}
        {caption && (
          <div className="pointer-events-none absolute inset-x-0 bottom-7 flex justify-center px-10">
            <span className="bg-black/62 px-3.5 py-2 text-center text-[21px] font-semibold leading-[1.4]">{caption}</span>
          </div>
        )}
      </div>

      <div className="flex flex-col gap-3">
        <div className="flex items-center gap-4">
          <button
            type="button"
            onClick={toggle}
            disabled={!src}
            aria-label={playing ? "일시정지" : "재생"}
            className="grid size-10 place-items-center bg-fg text-[13px] text-bg disabled:opacity-40"
          >
            <span aria-hidden="true">{playing ? "❚❚" : "▶"}</span>
          </button>
          <span className="font-mono text-sm">
            <span className="text-accent">{timecode(currentTime)}</span>
            <span className="text-fg-subtle"> / {timecode(duration)}</span>
          </span>
          <span className="flex-1" />
          <span className="font-mono text-[11px] text-fg-subtle">1.0×</span>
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
          className="relative h-8 cursor-pointer overflow-hidden border border-white/6 bg-surface"
        >
          <div className="absolute inset-y-0 left-0 bg-accent-soft" style={{ width: pct(currentTime) }} />
          {ticks.map((t, i) => (
            <span key={i} className={`absolute inset-y-[9px] w-0.5 ${TICK_BG[t.tone]}`} style={{ left: pct(t.start) }} />
          ))}
          <span className="absolute inset-y-0 w-0.5 bg-accent" style={{ left: pct(currentTime) }} />
        </div>
        <div aria-hidden="true" className="flex justify-between font-mono text-[11px] text-fg-subtle">
          {[0, 0.25, 0.5, 0.75, 1].map((f) => (
            <span key={f}>{clock2(duration * f)}</span>
          ))}
        </div>
      </div>
    </>
  );
}
