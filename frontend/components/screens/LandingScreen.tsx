import Link from "next/link";
import { AppHeader } from "@/components/AppHeader";
import { Logo } from "@/components/Logo";
import { FaceStage } from "@/components/landing/FaceStage";
import { IntroStage } from "@/components/landing/IntroStage";
import { PromoStage } from "@/components/landing/PromoStage";
import { Reveal } from "@/components/landing/Reveal";
import { SERVICE_DESCRIPTION } from "@/lib/brand";

// 누르면 살짝 눌린다(160ms). 노란 채움은 주 버튼 하나에만 쓴다.
const BTN = "inline-flex h-12 items-center justify-center rounded-md px-6 text-base font-bold no-underline transition-[transform,background-color] duration-150 ease-[cubic-bezier(0.23,1,0.32,1)] active:scale-[0.97]";
const PRIMARY = `${BTN} bg-accent text-accent-ink hover:bg-[#f5cd6b]`;
const SECONDARY = `${BTN} border border-line-strong bg-surface text-fg hover:bg-raised`;

const FEATURES = [
  {
    id: "shorts",
    title: "긴 영상 하나로 숏폼 다섯 개까지",
    desc: "AI가 이야기 흐름을 보고 볼 만한 구간을 2~5개 고른 뒤, 주인공 둘레로 9:16 화면을 다시 잡고 자막을 입혀요. 주인공이 아닌 얼굴은 기본으로 흐리게 가려요.",
    steps: ["영상 올리기", "주인공 고르기", "자막 확인", "숏폼 받기"],
    facts: ["10분 이하", "1080p 이하", "처리 약 5~15분"],
    href: "/video",
    cta: "숏폼 만들러 가기",
    stage: <FaceStage />,
  },
  {
    id: "promo",
    title: "사진 몇 장으로 홍보 영상 한 편",
    desc: "상품이나 가게 사진과 한두 줄 설명을 주면, 장면을 짜서 문구와 배경음악, AI 음성을 넣은 15~30초 세로 영상을 만들어요. 사진과 설명에 없는 내용은 지어내지 않아요.",
    steps: ["사진 올리기", "설명 쓰기", "영상 받기"],
    facts: ["사진 1~5장", "15~30초", "AI 음성 표시"],
    href: "/photo",
    cta: "홍보 영상 만들러 가기",
    stage: <PromoStage />,
  },
];

/** /: 처음 들어온 사람에게 무엇을 하는 곳인지 보여 주고 두 입구(/video, /photo)로 보낸다. 로그인 없이 볼 수 있다. */
export function LandingScreen() {
  return (
    <>
      <AppHeader />
      <main id="main" className="flex flex-col">
        <section className="mx-auto flex w-full max-w-[1200px] flex-col gap-10 px-5 pb-14 pt-9 md:px-10 md:pb-20 md:pt-14 lg:grid lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:min-h-[calc(100svh-65px)] lg:items-center lg:gap-14 lg:py-12">
          <div className="flex flex-col gap-6">
            <h1 className="m-0 font-head text-[38px] leading-[1.12] tracking-[-0.04em] md:text-[56px] md:leading-[1.06]">
              긴 영상에서
              <br />
              숏폼만 골라 잘라요
            </h1>
            <p className="m-0 max-w-[34em] text-[16px] leading-[1.7] text-fg-muted [text-wrap:pretty] md:text-[17px]">
              영상을 올리면 AI가 볼 만한 구간을 고르고, 다른 사람 얼굴은 가리고, 세로 화면에 자막까지 입혀 드려요. 사진 몇 장으로
              홍보 영상도 만들 수 있어요.
            </p>
            <div className="flex flex-col gap-2.5 min-[420px]:flex-row">
              <Link href="/video" className={PRIMARY}>
                숏폼 만들러 가기
              </Link>
              <Link href="/photo" className={SECONDARY}>
                홍보 영상 만들러 가기
              </Link>
            </div>
          </div>
          <IntroStage />
        </section>

        <section aria-label="할 수 있는 일" className="border-y border-line bg-surface">
          <div className="mx-auto grid w-full max-w-[1200px] lg:grid-cols-2">
            {FEATURES.map((f, i) => (
              <Reveal
                key={f.id}
                delay={i * 80}
                className={`flex flex-col gap-7 px-5 py-12 md:px-10 md:py-16 ${i > 0 ? "border-t border-line lg:border-l lg:border-t-0" : ""}`}
              >
                <div className="flex flex-col gap-3">
                  <h2 id={f.id} className="m-0 font-head text-[24px] leading-[1.25] tracking-[-0.03em] md:text-[30px]">
                    {f.title}
                  </h2>
                  <p className="m-0 max-w-[36em] leading-[1.7] text-fg-muted [text-wrap:pretty]">{f.desc}</p>
                </div>
                <div className="flex min-h-[220px] items-center justify-center rounded-sm border border-line bg-bg px-5 py-8">{f.stage}</div>
                <ol aria-label="진행 순서" className="m-0 flex list-none flex-wrap items-center gap-x-2.5 gap-y-1 p-0 text-[14px] font-semibold text-fg-muted">
                  {f.steps.map((s, j) => (
                    <li key={s} className="flex items-center gap-2.5">
                      {j > 0 && (
                        <span aria-hidden="true" className="text-fg-subtle">
                          ›
                        </span>
                      )}
                      {s}
                    </li>
                  ))}
                </ol>
                <ul aria-label="조건" className="m-0 flex list-none flex-wrap gap-x-4 gap-y-1 p-0 text-[14px] text-fg-subtle">
                  {f.facts.map((t) => (
                    <li key={t} className="flex items-center gap-2">
                      <span aria-hidden="true" className="size-1 rounded-full bg-fg-subtle" />
                      {t}
                    </li>
                  ))}
                </ul>
                <Link href={f.href} className={`${i === 0 ? PRIMARY : SECONDARY} self-start`} aria-describedby={f.id}>
                  {f.cta}
                </Link>
              </Reveal>
            ))}
          </div>
        </section>
      </main>

      <footer>
        <div className="mx-auto flex max-w-[1200px] flex-col gap-2 px-5 py-8 md:flex-row md:items-center md:justify-between md:px-10">
          <Logo small />
          <p className="m-0 text-sm text-fg-subtle">
            {SERVICE_DESCRIPTION}{" "}
            <Link href="/terms" className="text-fg-muted underline underline-offset-[3px]">
              이용 약관
            </Link>
          </p>
        </div>
      </footer>
    </>
  );
}
