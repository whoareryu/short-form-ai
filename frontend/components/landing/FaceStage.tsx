import type { CSSProperties } from "react";
import { Reveal } from "@/components/landing/Tilt";

/**
 * 인물 포커스 그림: 16:9 원본 장면에서 주인공 둘레로 9:16 테두리가 잡히고, 테두리 바깥이 어두워지고, 다른 얼굴 셋이 흐려진 뒤
 * 장면이 주인공 쪽으로 12% 줌인한다(2026-12-17 지시서). 화면에 들어올 때 한 번, 마우스를 올릴 때마다 다시 움직인다(Reveal).
 * 움직임 줄이기 설정이나 처음부터 보이는 경우에는 끝 모습(줌인, 흐림)으로 멈춰 있다.
 * 얼굴은 도형이다. 설명용이라 화면 읽기 도구에는 숨기고 옆 설명이 뜻을 전한다.
 */
// 사람 넷: 자리(%), 폭(%), 색. 주인공은 HERO 번째다.
const PEOPLE = [
  { left: 7, w: 15, top: 30, head: "#94a3b8", body: "#64748b" },
  { left: 42, w: 18, top: 20, head: "#cbd5e1", body: "#94a3b8" },
  { left: 68, w: 14, top: 32, head: "#a3b0c2", body: "#5b6b82" },
  { left: 83, w: 13, top: 36, head: "#8391a6", body: "#475569" },
];
const HERO = 1;
// 9:16 테두리: 16:9 장면 안에서 폭은 (9/16)² ≈ 31.6%, 가운데는 주인공 가운데(51%).
const CROP_W = 31.6;
const CROP_L = 51 - CROP_W / 2;
const d = (ms: number) => ({ "--d": `${ms}ms` }) as CSSProperties;

export function FaceStage() {
  return (
    <div aria-hidden="true" className="flex w-full flex-col items-center gap-5 select-none">
      <Reveal className="relative aspect-video w-full max-w-[380px] overflow-hidden rounded-lg bg-[#1f2937] ring-1 ring-white/10">
        {/* 장면 전체가 마지막에 주인공 쪽으로 줌인한다(끝 모습은 1.12배). */}
        <div className="rv-zoom absolute inset-0" style={{ transform: "scale(1.12)", transformOrigin: "51% 55%", ...d(1250) }}>
          <span className="absolute inset-x-0 bottom-0 h-[30%] bg-white/[0.04]" />
          {PEOPLE.map((p, i) => (
            <span key={i} className="absolute bottom-0" style={{ left: `${p.left}%`, width: `${p.w}%`, top: `${p.top}%` }}>
              <span className="absolute left-1/2 top-0 aspect-square w-[52%] -translate-x-1/2 rounded-full" style={{ background: p.head }} />
              <span className="absolute inset-x-0 bottom-0 top-[50%] rounded-t-full" style={{ background: p.body }} />
              {/* 다른 얼굴은 흐리게: 흐림 판이 나타난다 */}
              {i !== HERO && <span className="rv-fade absolute -inset-1 rounded-lg bg-media/30 backdrop-blur-[5px]" style={d(900 + i * 60)} />}
            </span>
          ))}
          {/* 9:16 테두리 바깥을 어둡게 덮는다(양쪽에서 안으로) */}
          <span className="rv-grow-x absolute inset-y-0 left-0 bg-black/50" style={{ width: `${CROP_L}%`, ...d(650) }} />
          <span className="rv-grow-x-r absolute inset-y-0 right-0 bg-black/50" style={{ width: `${100 - CROP_L - CROP_W}%`, ...d(650) }} />
          {/* 9:16 테두리: 튀어나오며 주인공 둘레에 자리 잡는다 */}
          <span className="rv-pop absolute inset-y-[8%] rounded-[3px] border-2 border-accent" style={{ left: `${CROP_L}%`, width: `${CROP_W}%`, ...d(250) }}>
            <span className="absolute left-1 top-1 rounded-[3px] bg-accent px-1 font-mono text-[9px] font-semibold leading-[1.5] text-white">9:16</span>
          </span>
        </div>
      </Reveal>
      <span className="flex items-center gap-3 text-[13px] text-fg-muted">
        <span className="font-semibold text-fg">주인공 1명</span>
        <span>나머지 얼굴 3개는 흐리게</span>
      </span>
    </div>
  );
}
