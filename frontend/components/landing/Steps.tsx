import Image from "next/image";
import type { ReactNode } from "react";
import { ClipCard } from "@/components/landing/ClipCard";
import { IntroStage } from "@/components/landing/IntroStage";
import { Marker } from "@/components/landing/Marker";
import { PlayInView } from "@/components/landing/PlayInView";
import { CLIPS } from "@/components/landing/media";

/** 우리 화면 캡처(가짜 데이터로 자동 캡처한 390px 화면의 위쪽). 휴대폰 테두리 안에 넣는다. */
function Phone({ shot, alt, className = "" }: { shot: string; alt: string; className?: string }) {
  return (
    <span className={`block w-full max-w-[200px] rounded-[22px] border border-line-strong bg-media p-1.5 ${className}`}>
      <Image
        src={`/landing/screen-${shot}.jpg`}
        alt={alt}
        width={600}
        height={1000}
        sizes="200px"
        className="block h-auto w-full rounded-[16px]"
      />
    </span>
  );
}

/** 단계마다 트랙 위 클립 하나. at은 그 클립의 시작 타임코드(설명용 그림), label은 클립 이름. */
const STEPS: { title: string; desc: string; media: ReactNode; label: string; at: string }[] = [
  {
    title: "긴 영상을 올려요",
    desc: "브이로그, 강의, 인터뷰처럼 10분 이하 영상이면 돼요. 올리는 동안 다른 일을 해도 괜찮아요.",
    media: <Phone shot="upload" alt="영상 선택 버튼이 있는 업로드 화면" />,
    label: "올리기",
    at: "00:00:00:00",
  },
  {
    title: "AI가 볼 만한 구간을 골라요",
    desc: "이야기 흐름을 읽고 2~5개 구간을 고른 뒤, 주인공 둘레로 9:16 화면을 다시 잡아요. 다른 사람 얼굴은 흐리게 가려요.",
    media: (
      <PlayInView className="w-full max-w-[520px]">
        <IntroStage />
      </PlayInView>
    ),
    label: "AI 편집",
    at: "00:00:02:10",
  },
  {
    title: "주인공과 자막을 확인해요",
    desc: "AI가 찾은 인물 중 주인공을 누르고, 잘못 들린 자막 단어만 고치면 돼요. 말소리가 없는 영상은 자막 단계를 건너뛰어요.",
    media: (
      <div className="flex items-start justify-center">
        <Phone shot="protagonist" alt="찾은 인물 가운데 주인공을 고르는 화면" className="relative z-[1] max-w-[150px]" />
        <Phone shot="transcript" alt="자막 문장을 고치는 화면" className="-ml-6 mt-10 max-w-[150px]" />
      </div>
    ),
    label: "확인",
    at: "00:00:05:04",
  },
  {
    title: "완성된 영상을 받아요",
    desc: "보통 5~15분이면 끝나요. 숏폼마다 미리 보고 바로 내려받을 수 있어요.",
    media: (
      <div className="flex items-end justify-center gap-3">
        <Phone shot="result" alt="숏폼 3개가 준비됐다는 결과 화면" className="max-w-[150px]" />
        <span className="block w-[118px] shadow-[0_18px_40px_-18px_rgb(22_23_26/0.5)]">
          <ClipCard clip={CLIPS.light} />
        </span>
      </div>
    ),
    label: "받기",
    at: "00:00:15:00",
  },
];

const CLIP_BG = ["bg-clip-1", "bg-clip-2", "bg-clip-3", "bg-clip-4"];

/**
 * 숏폼이 만들어지는 순서. 앱의 네 단계(업로드 → 인물 선택 → 자막 검토 → 결과)와 같은 순서다.
 * 넓은 화면에서는 네 단계가 트랙 위 클립처럼 가로로 이어지고(맨 위 색 블록이 한 줄 트랙이 된다), 좁은 화면에서는 왼쪽 선을 따라 세로로 쌓인다.
 */
export function Steps() {
  return (
    <section aria-labelledby="steps-title" className="scene border-y border-line bg-white">
      <div className="mx-auto flex w-full max-w-[1320px] flex-col gap-12 px-5 py-16 md:px-10 md:py-24">
        <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between md:gap-10">
          <div className="flex flex-col gap-4">
            <Marker n="02" tc="00:00:08:00">
              만드는 순서
            </Marker>
            <h2 id="steps-title" className="m-0 text-title-page text-ink">
              올리고 기다리면 편집이 끝나요
            </h2>
          </div>
          <p className="m-0 max-w-[30em] leading-[1.7] text-fg-muted [text-wrap:pretty]">
            사람이 하는 일은 영상 올리기와 확인 두 번이에요. 구간 고르기, 세로 화면 다시 잡기, 자막 입히기 같은 편집은 CutPick이 다 해요.
          </p>
        </div>
        <ol className="m-0 grid list-none gap-y-12 p-0 lg:grid-cols-[3fr_5fr_4fr_4fr] lg:gap-y-0">
          {STEPS.map((s, i) => (
            <li key={s.title} className="flex flex-col gap-6 border-l border-line pl-5 lg:pl-0 lg:pr-0">
              {/* 트랙 위 클립(장식): 넓은 화면에서는 이웃 단계의 블록과 이어져 한 줄 트랙이 된다. 순서는 목록(ol)이 전한다. */}
              <div aria-hidden="true" className="flex flex-col gap-1.5 lg:pr-0.5">
                <span className="font-mono text-[12px] tabular-nums text-fg-subtle lg:pl-3">{s.at}</span>
                <span className={`flex h-9 items-center gap-2 rounded-[3px] px-3 text-[13px] font-semibold text-white ${CLIP_BG[i]}`}>
                  <span className="font-mono tabular-nums">{String(i + 1).padStart(2, "0")}</span>
                  {s.label}
                </span>
              </div>
              <div className="flex flex-col gap-2.5 lg:px-5">
                <h3 className="m-0 font-head text-[21px] font-bold leading-[1.3] tracking-[-0.025em] md:text-[23px]">{s.title}</h3>
                <p className="m-0 max-w-[30em] text-[15px] leading-[1.7] text-fg-muted [text-wrap:pretty]">{s.desc}</p>
              </div>
              <div className="mt-auto flex justify-center overflow-x-clip px-1 pt-2 lg:px-5">{s.media}</div>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
