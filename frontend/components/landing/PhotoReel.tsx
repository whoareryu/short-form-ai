import Image from "next/image";
import type { CSSProperties } from "react";
import { ClipCard } from "@/components/landing/ClipCard";
import { CLIPS } from "@/components/landing/media";
import { Reveal } from "@/components/landing/Tilt";

/**
 * 사진 홍보 영상 예: 넣은 사진 넉 장(FLUX로 만든 가상 상품 사진)과 그 사진으로 나온 홍보 영상.
 * 움직임(2026-12-17 지시서): 화면에 들어오면 사진 넉 장이 사방에서 날아와 모이고(90ms 간격), 화살표가 밀려 나온 뒤
 * 홍보 영상 카드가 옆으로 돌아 서며 조립되고, 문구·배경음악·AI 음성 칩이 차례로 붙는다. 마우스를 올릴 때마다 다시 움직인다.
 */
// 날아오는 시작 자리(기준값). 실제 거리·각도는 globals.css rvFly에서 --motion을 곱한다(1.5면 최대 105px·24deg).
const FLY = [
  { fx: "-70px", fy: "-46px", fr: "-16deg" },
  { fx: "56px", fy: "-58px", fr: "14deg" },
  { fx: "-62px", fy: "52px", fr: "12deg" },
  { fx: "64px", fy: "44px", fr: "-12deg" },
];
const PARTS = ["문구", "배경음악", "AI 음성"];
const vars = (o: Record<string, string>) => o as CSSProperties;

export function PhotoReel() {
  return (
    <Reveal className="flex w-full max-w-[440px] flex-col items-center gap-4">
      <div className="flex w-full items-center justify-center gap-4 md:gap-6">
        <ul aria-label="넣은 사진 4장" className="m-0 grid w-[48%] max-w-[176px] list-none grid-cols-2 gap-1.5 p-0">
          {FLY.map((f, j) => (
            <li
              key={j}
              className="rv-fly relative overflow-hidden rounded-md border border-line"
              style={vars({ "--d": `${j * 90}ms`, "--fx": f.fx, "--fy": f.fy, "--fr": f.fr })}
            >
              <Image src={`/landing/photo-latte-${j + 1}.jpg`} alt="" width={400} height={533} sizes="(max-width: 640px) 64px, 100px" className="block h-auto w-full" />
              <span className="absolute left-1 top-1 grid size-4 place-items-center rounded-full bg-accent text-[10px] font-bold text-accent-ink">
                {j + 1}
              </span>
            </li>
          ))}
        </ul>
        <svg
          aria-hidden="true"
          viewBox="0 0 16 16"
          className="rv-slide size-5 flex-none text-fg-subtle"
          style={vars({ "--d": "480ms", "--from": "-10px" })}
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path d="M3 8h10M9 4l4 4-4 4" />
        </svg>
        <span className="flex w-[36%] max-w-[124px] flex-col items-center gap-2">
          <span className="rv-assemble block w-full" style={vars({ "--d": "600ms" })}>
            <ClipCard clip={CLIPS.latte} compact />
          </span>
          {/* 영상에 합쳐진 것: 문구·배경음악·AI 음성(카드 아래에 차례로 붙는다) */}
          <span aria-hidden="true" className="flex flex-wrap justify-center gap-1">
            {PARTS.map((t, j) => (
              <span
                key={t}
                className="rv-pop rounded-md bg-white/10 px-1.5 py-1 text-[10px] font-bold leading-none text-fg ring-1 ring-white/15"
                style={vars({ "--d": `${1150 + j * 140}ms` })}
              >
                {t}
              </span>
            ))}
          </span>
        </span>
      </div>
      <span className="text-[13px] text-fg-subtle">사진은 AI로 만든 가상 상품이에요</span>
    </Reveal>
  );
}
