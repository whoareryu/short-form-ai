import Link from "next/link";
import { AppHeader } from "@/components/AppHeader";
import { Logo, LogoMark } from "@/components/Logo";
import { ClipCard } from "@/components/landing/ClipCard";
import { FaceStage } from "@/components/landing/FaceStage";
import { HeroBackdrop } from "@/components/landing/HeroBackdrop";
import { HeroReel } from "@/components/landing/HeroReel";
import { INTRO_INIT, IntroControls, IntroVideo } from "@/components/landing/IntroPlayer";
import { CREDITS, GALLERY, type Clip } from "@/components/landing/media";
import { PhotoReel } from "@/components/landing/PhotoReel";
import { Reveal } from "@/components/landing/Reveal";
import { Steps } from "@/components/landing/Steps";
import { StickyCta } from "@/components/landing/StickyCta";
import { SERVICE_DESCRIPTION, SERVICE_NAME } from "@/lib/brand";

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
    stage: <PhotoReel />,
  },
];

/** 갤러리 카드 아래 한 줄: 남의 영상이면 원작자, 홍보 영상이면 가상 상품 표시. */
const origin = (c: Clip) => (c.source ? `원본 ${CREDITS[c.source].author}` : "가상 상품 · AI 예시");

/** /: 처음 들어온 사람에게 무엇을 하는 곳인지 실제 결과물로 보여 주고 두 입구(/video, /photo)로 보낸다. 로그인 없이 볼 수 있다. */
export function LandingScreen() {
  return (
    <>
      <AppHeader />
      <main id="main" className="flex flex-col">
        {/* 첫 그리기 전에 인트로를 틀지 정한다(IntroPlayer). */}
        <script dangerouslySetInnerHTML={{ __html: INTRO_INIT }} />
        <section className="relative isolate overflow-hidden">
          <HeroBackdrop />
          <div className="mx-auto flex w-full max-w-[1200px] flex-col gap-10 px-5 pb-14 pt-8 md:px-10 md:pb-20 md:pt-12 lg:grid lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:min-h-[calc(100svh-65px)] lg:items-center lg:gap-14 lg:py-12">
            <div className="flex flex-col gap-6">
              <div className="glass-panel flex items-center gap-4 self-start rounded-lg py-4 pl-5 pr-6 md:gap-5 md:py-5 md:pl-6 md:pr-8">
                <span aria-hidden="true" className="flex h-12 w-7 flex-none items-center justify-center md:h-14 md:w-8">
                  <span className="flex scale-[2] md:scale-[2.3]">
                    <LogoMark />
                  </span>
                </span>
                <div className="flex flex-col gap-1.5">
                  <p className="m-0 flex items-baseline gap-2.5">
                    <span className="relative font-head text-[34px] font-bold leading-none tracking-[-0.04em] md:text-[44px]">
                      <span className="brand-wipe inline-block">{SERVICE_NAME}</span>
                      <span aria-hidden="true" className="brand-head pointer-events-none absolute -inset-y-1.5 inset-x-0">
                        <span className="absolute inset-y-0 left-0 w-0.5 bg-accent-text" />
                      </span>
                    </span>
                    <span className="text-[15px] font-bold text-accent-text md:text-[17px]">컷픽</span>
                  </p>
                  <p className="m-0 text-[14px] leading-[1.5] text-fg-muted md:text-[15px]">긴 영상에서 숏폼을 골라 편집해 주는 서비스</p>
                </div>
              </div>
              <h1 className="m-0 font-head text-[38px] leading-[1.12] tracking-[-0.04em] md:text-[56px] md:leading-[1.06]">
                긴 영상에서
                <br />
                <span className="text-accent-text">숏폼만</span> 골라 잘라요
              </h1>
              <p className="m-0 max-w-[34em] text-[16px] leading-[1.7] text-fg-muted [text-wrap:pretty] md:text-[17px]">
                영상을 올리면 AI가 볼 만한 구간을 고르고, 다른 사람 얼굴은 가리고, 세로 화면에 자막까지 입혀 드려요. 사진 몇 장으로
                홍보 영상도 만들 수 있어요.
              </p>
              <div id="hero-cta" className="flex flex-col gap-2.5 min-[420px]:flex-row">
                <Link href="/video" className={PRIMARY}>
                  숏폼 만들러 가기
                </Link>
                <Link href="/photo" className={SECONDARY}>
                  홍보 영상 만들러 가기
                </Link>
              </div>
              <ul aria-label="조건" className="m-0 flex list-none flex-wrap gap-x-4 gap-y-1 p-0 text-[14px] text-fg-subtle">
                {["10분 이하 영상", "숏폼 2~5개", "처리 약 5~15분"].map((t) => (
                  <li key={t} className="flex items-center gap-2">
                    <span aria-hidden="true" className="size-1 rounded-full bg-fg-subtle" />
                    {t}
                  </li>
                ))}
              </ul>
            </div>
            <div className="glass-panel flex flex-col gap-3 rounded-lg p-3 md:gap-4 md:p-5">
              <div className="flex items-center justify-between gap-3">
                <span className="flex items-center gap-2 text-[13px] font-semibold text-fg-muted">
                  <span aria-hidden="true" className="size-2 rounded-full bg-accent" />
                  미리보기
                </span>
                <IntroControls />
              </div>
              <p className="sr-only">
                소개 영상: 긴 영상의 타임라인에서 재생 헤드가 볼 만한 구간 넷을 고르고, 고른 구간이 9:16 숏폼으로 바뀐 뒤 CutPick 로고로 끝나요.
              </p>
              <HeroReel>
                <IntroVideo />
              </HeroReel>
            </div>
          </div>
        </section>

        <Steps />

        <section aria-labelledby="gallery-title" className="border-t border-line bg-surface">
          <div className="mx-auto flex w-full max-w-[1200px] flex-col gap-8 px-5 py-14 md:px-10 md:py-20">
            <div className="flex flex-col gap-3">
              <h2 id="gallery-title" className="m-0 font-head text-[28px] leading-[1.2] tracking-[-0.03em] md:text-[40px]">
                CutPick이 실제로 만든 영상
              </h2>
              <p className="m-0 max-w-[36em] leading-[1.7] text-fg-muted [text-wrap:pretty]">
                손대지 않은 결과물에서 몇 초씩 잘라 소리 없이 보여 드려요. 숏폼의 원본 영상은 페이지 아래에 출처를 적었어요.
              </p>
            </div>
            <ul className="m-0 grid list-none grid-cols-2 gap-x-3 gap-y-6 p-0 md:grid-cols-3 lg:grid-cols-4 lg:gap-x-5">
              {GALLERY.map((c) => (
                <li key={c.name} className="flex flex-col gap-2.5">
                  <ClipCard clip={c} />
                  <div className="flex flex-col gap-0.5">
                    <span className="text-[15px] font-semibold leading-[1.4] text-fg">{c.title}</span>
                    <span className="text-[13px] text-fg-subtle">{origin(c)}</span>
                  </div>
                </li>
              ))}
              <li className="flex">
                <div className="flex aspect-[9/16] w-full flex-col justify-end gap-3 rounded-md border border-dashed border-line-strong p-4">
                  <span className="font-head text-[19px] font-bold leading-[1.35] tracking-[-0.02em] md:text-[22px]">
                    다음 숏폼은
                    <br />
                    내 영상으로
                  </span>
                  <Link href="/video" className={`${PRIMARY} h-11 px-4 text-[15px]`}>
                    숏폼 만들러 가기
                  </Link>
                </div>
              </li>
            </ul>
          </div>
        </section>

        <section aria-label="할 수 있는 일" className="border-t border-line">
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
                <div className="flex min-h-[220px] items-center justify-center rounded-sm border border-line bg-surface px-5 py-8">{f.stage}</div>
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

      <footer className="border-t border-line">
        <div className="mx-auto flex max-w-[1200px] flex-col gap-6 px-5 pb-28 pt-10 md:px-10">
          <div className="flex flex-col gap-2 text-[13px] leading-[1.6] text-fg-subtle">
            <h2 className="m-0 text-[13px] font-semibold text-fg-muted">영상 출처</h2>
            <p className="m-0 max-w-[60em]">
              숏폼 예시는 아래 CC BY 영상으로 CutPick이 만든 결과물을 잘라 쓴 것이에요(모르는 행인이 크게 나오는 장면은 뺐어요). 원작자와 영상에 감사드려요. 원작자가 CutPick을 추천한 것은 아니에요. 내려 달라고 하시면 바로 내릴게요.
            </p>
            <ul className="m-0 flex list-none flex-col gap-1 p-0">
              {Object.values(CREDITS).map((c) => (
                <li key={c.url}>
                  <a href={c.url} target="_blank" rel="noopener noreferrer" className="text-fg-muted underline underline-offset-[3px]">
                    {c.title}
                  </a>{" "}
                  / {c.author} / {c.license}
                </li>
              ))}
            </ul>
            <p className="m-0 max-w-[60em]">
              홍보 영상 예시의 군밤 크림 라떼와 가게 이름은 실제로 팔지 않는 가상 상품이고, 사진은 AI(FLUX)로 만든 예시예요.
            </p>
          </div>
          <div className="flex flex-col gap-2 md:flex-row md:items-center md:justify-between">
            <Logo small />
            <p className="m-0 text-sm text-fg-subtle">
              {SERVICE_DESCRIPTION}{" "}
              <Link href="/terms" className="text-fg-muted underline underline-offset-[3px]">
                이용 약관
              </Link>{" "}
              <Link href="/privacy" className="font-semibold text-fg-muted underline underline-offset-[3px]">
                개인정보처리방침
              </Link>
            </p>
          </div>
        </div>
      </footer>
      <StickyCta />
    </>
  );
}
