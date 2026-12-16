import Image from "next/image";
import type { ReactNode } from "react";
import { ClipCard } from "@/components/landing/ClipCard";
import { IntroStage } from "@/components/landing/IntroStage";
import { CLIPS } from "@/components/landing/media";

/** 우리 화면 캡처(가짜 데이터로 자동 캡처한 390px 화면의 위쪽). 휴대폰 테두리 안에 넣는다. */
function Phone({ shot, alt, className = "" }: { shot: string; alt: string; className?: string }) {
  return (
    <span className={`block w-full max-w-[220px] rounded-[22px] border border-line-strong bg-media p-1.5 ${className}`}>
      <Image
        src={`/landing/screen-${shot}.jpg`}
        alt={alt}
        width={600}
        height={1000}
        sizes="220px"
        className="block h-auto w-full rounded-[16px]"
      />
    </span>
  );
}

const STEPS: { title: string; desc: string; media: ReactNode }[] = [
  {
    title: "긴 영상을 올려요",
    desc: "브이로그, 강의, 인터뷰처럼 10분 이하 영상이면 돼요. 올리는 동안 다른 일을 해도 괜찮아요.",
    media: <Phone shot="upload" alt="영상 선택 버튼이 있는 업로드 화면" />,
  },
  {
    title: "AI가 볼 만한 구간을 골라요",
    desc: "이야기 흐름을 읽고 2~5개 구간을 고른 뒤, 주인공 둘레로 9:16 화면을 다시 잡아요. 다른 사람 얼굴은 흐리게 가려요.",
    media: (
      <div className="w-full max-w-[520px]">
        <IntroStage />
      </div>
    ),
  },
  {
    title: "주인공과 자막을 확인해요",
    desc: "AI가 찾은 인물 중 주인공을 누르고, 잘못 들린 자막 단어만 고치면 돼요. 말소리가 없는 영상은 자막 단계를 건너뛰어요.",
    media: (
      <div className="flex items-start justify-center">
        <Phone shot="protagonist" alt="찾은 인물 가운데 주인공을 고르는 화면" className="relative z-[1] -rotate-3" />
        <Phone shot="transcript" alt="자막 문장을 고치는 화면" className="-ml-10 mt-8 rotate-3" />
      </div>
    ),
  },
  {
    title: "완성된 영상을 받아요",
    desc: "보통 5~15분이면 끝나요. 숏폼마다 미리 보고 바로 내려받을 수 있어요.",
    media: (
      <div className="flex items-end justify-center gap-4">
        <Phone shot="result" alt="숏폼 3개가 준비됐다는 결과 화면" />
        <span className="block w-[150px] rotate-2 shadow-[0_18px_40px_rgba(0,0,0,0.35)]">
          <ClipCard clip={CLIPS.light} />
        </span>
      </div>
    ),
  },
];

/** 숏폼이 만들어지는 순서. 앱의 네 단계(업로드 → 인물 선택 → 자막 검토 → 결과)와 같은 순서다. 청록 안개 컬러 섹션. */
export function Steps() {
  return (
    <section aria-labelledby="steps-title" className="scene relative isolate overflow-hidden bg-teal-mist">
      {/* 안개: 흐린 청록 덩어리 둘과 작은 입자 */}
      <div aria-hidden="true" className="pointer-events-none absolute inset-0 -z-[1]">
        <span className="absolute -left-[10%] top-[8%] size-[60vmax] rounded-full bg-[radial-gradient(closest-side,rgb(95_169_181/0.45),transparent)]" />
        <span className="absolute -right-[15%] top-[45%] size-[55vmax] rounded-full bg-[radial-gradient(closest-side,rgb(46_127_140/0.28),transparent)]" />
        <span className="absolute inset-0 bg-[radial-gradient(circle,rgb(79_179_192/0.55)_1.5px,transparent_2px)] [background-size:46px_46px] [mask-image:linear-gradient(180deg,black,transparent_60%)]" />
      </div>
      <div className="mx-auto flex w-full max-w-[1320px] flex-col gap-10 px-5 py-16 md:px-10 md:py-24">
        <div className="flex flex-col gap-4">
          <h2 id="steps-title" className="mega m-0 max-w-[11em] text-[clamp(36px,6.6vw,92px)] text-ink">
            올리고 기다리면 편집이 끝나요
          </h2>
          <p className="m-0 max-w-[36em] leading-[1.7] text-fg-muted [text-wrap:pretty]">
            사람이 하는 일은 영상 올리기와 확인 두 번이에요. 구간 고르기, 세로 화면 다시 잡기, 자막 입히기 같은 편집은 CutPick이 다 해요.
          </p>
        </div>
        <ol className="m-0 flex list-none flex-col p-0">
          {STEPS.map((s, i) => (
            <li
              key={s.title}
              className="grid gap-6 border-t border-teal/30 py-10 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:items-center lg:gap-14"
            >
              <div className="flex flex-col gap-4">
                {/* 얇은 외곽선 대형 숫자(장식). 순서는 목록(ol)이 전한다. */}
                <span
                  className="mega text-[72px] leading-[0.9] text-transparent [-webkit-text-stroke:1.5px_var(--color-teal)] md:text-[104px]"
                  aria-hidden="true"
                >
                  {String(i + 1).padStart(2, "0")}
                </span>
                <div className="flex flex-col gap-2.5">
                  <h3 className="m-0 font-head text-[22px] font-bold leading-[1.3] tracking-[-0.02em] md:text-[26px]">{s.title}</h3>
                  <p className="m-0 max-w-[30em] leading-[1.7] text-fg-muted [text-wrap:pretty]">{s.desc}</p>
                </div>
              </div>
              <div className="glass flex min-h-[280px] items-center justify-center overflow-hidden rounded-[12px] px-5 py-8">
                {s.media}
              </div>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
