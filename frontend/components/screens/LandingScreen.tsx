import Link from "next/link";
import { AppHeader } from "@/components/AppHeader";
import { Logo, LogoMark } from "@/components/Logo";
import { ClipCard } from "@/components/landing/ClipCard";
import { FaceStage } from "@/components/landing/FaceStage";
import { HeroBackdrop } from "@/components/landing/HeroBackdrop";
import { HeroReel } from "@/components/landing/HeroReel";
import { HeroTilt } from "@/components/landing/HeroTilt";
import { INTRO_INIT, IntroReplay, IntroSplash } from "@/components/landing/IntroPlayer";
import { CREDITS, GALLERY, type Clip } from "@/components/landing/media";
import { ParticlePill } from "@/components/landing/ParticlePill";
import { PhotoReel } from "@/components/landing/PhotoReel";
import { Reveal } from "@/components/landing/Reveal";
import { Steps } from "@/components/landing/Steps";
import { Sticker } from "@/components/landing/Sticker";
import { StickyCta } from "@/components/landing/StickyCta";
import { SERVICE_DESCRIPTION, SERVICE_NAME } from "@/lib/brand";

// 누르면 살짝 눌린다(160ms). 코발트 채움은 주 버튼에만, 검정 채움은 홍보 영상(코랄 칸) 입구에 쓴다.
const BTN = "inline-flex h-12 items-center justify-center rounded-md px-6 text-base font-bold no-underline transition-[transform,background-color] duration-150 ease-[cubic-bezier(0.23,1,0.32,1)] active:scale-[0.97]";
const PRIMARY = `${BTN} bg-accent text-accent-ink hover:bg-accent-hover`;
const SECONDARY = `${BTN} border border-ink/80 bg-white/60 text-ink hover:bg-white`;
const INK = `${BTN} bg-bead text-white hover:bg-ink`;
const ON_DEEP = `${BTN} bg-white text-cobalt hover:bg-cobalt-mist`;

const FEATURES = [
  {
    id: "shorts",
    title: "영상 편집: 긴 영상 하나를 숏폼 여러 편으로",
    desc: "AI가 이야기 흐름을 보고 볼 만한 구간을 2~5개 고른 뒤, 주인공 둘레로 9:16 화면을 다시 잡고 자막을 입혀요. 주인공이 아닌 얼굴은 기본으로 흐리게 가려요.",
    steps: ["영상 올리기", "주인공 고르기", "자막 확인", "숏폼 받기"],
    facts: ["10분 이하", "1080p 이하", "처리 약 5~15분"],
    href: "/video",
    cta: "숏폼 편집하기",
    stage: <FaceStage />,
    tone: "cobalt",
  },
  {
    id: "promo",
    title: "영상 제작: 사진 몇 장으로 홍보 영상 한 편",
    desc: "상품이나 가게 사진과 한두 줄 설명을 주면, 장면을 짜서 문구와 배경음악, AI 음성을 넣은 15~30초 세로 영상을 만들어요. 사진과 설명에 없는 내용은 지어내지 않아요.",
    steps: ["사진 올리기", "설명 쓰기", "영상 받기"],
    facts: ["사진 1~5장", "15~30초", "AI 음성 표시"],
    href: "/photo",
    cta: "홍보 영상 만들기",
    stage: <PhotoReel />,
    tone: "coral",
  },
] as const;

/** 갤러리 카드 아래 한 줄: 남의 영상이면 원작자, 홍보 영상이면 가상 상품 표시. */
const origin = (c: Clip) => (c.source ? `원본 ${CREDITS[c.source].author}` : "가상 상품 · AI 예시");

/** 기능 칸 아래 진행 순서와 조건 줄. 색은 둘레 섹션(scene·scene-deep)의 토큰을 따른다. */
function FeatureFacts({ f }: { f: (typeof FEATURES)[number] }) {
  return (
    <>
      <ol aria-label="진행 순서" className="m-0 flex list-none flex-wrap items-center gap-x-2.5 gap-y-1 p-0 text-[15px] font-semibold text-fg">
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
      <ul aria-label="조건" className="m-0 flex list-none flex-wrap gap-x-4 gap-y-1 p-0 text-[14px] text-fg-muted">
        {f.facts.map((t) => (
          <li key={t} className="flex items-center gap-2">
            <span aria-hidden="true" className="size-1 rounded-full bg-fg-subtle" />
            {t}
          </li>
        ))}
      </ul>
    </>
  );
}

/** /: 처음 들어온 사람에게 무엇을 하는 곳인지 실제 결과물로 보여 주고 두 입구(/video, /photo)로 보낸다. 로그인 없이 볼 수 있다. */
export function LandingScreen() {
  return (
    <>
      <AppHeader light />
      <main id="main" className="flex flex-col">
        {/* 첫 그리기 전에 인트로를 틀지 정한다(IntroPlayer). */}
        <script dangerouslySetInnerHTML={{ __html: INTRO_INIT }} />
        <IntroSplash />
        <section className="scene relative isolate overflow-hidden bg-[linear-gradient(180deg,var(--color-cobalt-mist)_0%,#e5e9f2_100%)]">
          <HeroBackdrop />
          <Sticker kind="burst" className="sticker-spin absolute -right-8 top-4 -z-[1] size-[120px] text-orange-hi md:right-[5%] md:top-8 md:size-[190px]" />
          <div className="mx-auto flex w-full max-w-[1320px] flex-col gap-8 px-5 pb-14 pt-8 md:px-10 md:pb-20 md:pt-10 lg:gap-6">
            <h1 className="mega m-0 text-[clamp(44px,8.4vw,116px)] text-ink">
              영상 제작부터 편집까지,
              <br />
              <span className="inline-flex flex-wrap items-center gap-x-[0.25em]">
                <span className="text-cobalt">AI가 한 번에</span>
                <ParticlePill />
              </span>
            </h1>
            <div className="flex flex-col gap-10 lg:grid lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:items-start lg:gap-14">
              <div className="flex flex-col gap-6 lg:pt-4">
                <div className="glass flex items-center gap-4 self-start rounded-[12px] py-3.5 pl-5 pr-6">
                  <span aria-hidden="true" className="flex h-10 w-6 flex-none items-center justify-center">
                    <span className="flex scale-[1.7]">
                      <LogoMark />
                    </span>
                  </span>
                  <div className="flex flex-col gap-1">
                    <p className="m-0 flex items-baseline gap-2.5">
                      <span className="relative font-head text-[26px] font-bold leading-none tracking-[-0.04em] md:text-[30px]">
                        <span className="brand-wipe inline-block">{SERVICE_NAME}</span>
                        <span aria-hidden="true" className="brand-head pointer-events-none absolute -inset-y-1.5 inset-x-0">
                          <span className="absolute inset-y-0 left-0 w-0.5 bg-brand-text" />
                        </span>
                      </span>
                      <span className="text-[15px] font-bold text-accent-text">컷픽</span>
                    </p>
                    <p className="m-0 text-[14px] leading-[1.5] text-fg-muted">AI 영상 제작·편집 서비스</p>
                  </div>
                </div>
                <p className="m-0 max-w-[32em] text-[16px] leading-[1.7] text-fg-muted [text-wrap:pretty] md:text-[17px]">
                  긴 영상은 볼 만한 숏폼으로 다듬고, 사진 몇 장은 홍보 영상으로 만들어요. 구간 고르기, 얼굴 가리기, 자막과 음악까지 AI가
                  알아서 해 드려요.
                </p>
                <div id="hero-cta" className="flex flex-col gap-2.5 min-[420px]:flex-row">
                  <Link href="/video" className={`${PRIMARY} min-[420px]:min-w-[11.5rem]`}>
                    숏폼 편집하기
                  </Link>
                  <Link href="/photo" className={`${SECONDARY} min-[420px]:min-w-[11.5rem]`}>
                    홍보 영상 만들기
                  </Link>
                </div>
                <ul aria-label="조건" className="m-0 flex list-none flex-wrap gap-x-4 gap-y-1 p-0 text-[14px] text-fg-subtle">
                  {["숏폼 편집", "홍보 영상 제작", "자막·음악 자동"].map((t, i) => (
                    <li key={t} className="flex items-center gap-2">
                      <span aria-hidden="true" className={`size-1.5 rounded-full ${["bg-cobalt", "bg-coral", "bg-teal"][i]}`} />
                      {t}
                    </li>
                  ))}
                </ul>
              </div>
              <HeroTilt className="glass flex flex-col gap-3 rounded-[12px] p-3 md:gap-4 md:p-5">
                <div className="flex items-center justify-between gap-3">
                  <span className="flex items-center gap-2 text-[13px] font-semibold text-fg-muted">
                    <span aria-hidden="true" className="size-2 rounded-full bg-accent" />
                    미리보기
                  </span>
                  <IntroReplay />
                </div>
                <HeroReel />
              </HeroTilt>
            </div>
          </div>
        </section>

        <Steps />

        <section aria-labelledby="gallery-title" className="scene relative isolate overflow-hidden bg-stone">
          <Sticker kind="burst" className="sticker-spin absolute -right-10 top-6 -z-[1] size-[130px] text-orange md:right-[4%] md:top-12 md:size-[220px]" />
          <div className="mx-auto flex w-full max-w-[1320px] flex-col gap-10 px-5 py-16 md:px-10 md:py-24">
            <div className="flex flex-col gap-4">
              <h2 id="gallery-title" className="mega m-0 max-w-[10em] text-[clamp(36px,6.6vw,92px)] text-ink">
                CutPick이 실제로 만든 영상
              </h2>
              <p className="m-0 max-w-[36em] leading-[1.7] text-fg-muted [text-wrap:pretty]">
                손대지 않은 결과물에서 몇 초씩 잘라 소리 없이 보여 드려요. 숏폼의 원본 영상은 페이지 아래에 출처를 적었어요.
              </p>
            </div>
            <ul className="m-0 grid list-none grid-cols-2 gap-x-3 gap-y-6 p-0 md:grid-cols-3 lg:grid-cols-4 lg:gap-x-5">
              {GALLERY.map((c, i) => (
                <li key={c.name} className={`flex flex-col gap-2.5 ${i % 2 ? "lg:translate-y-8" : ""}`}>
                  <span className="block rounded-[10px] shadow-[0_22px_40px_-22px_rgb(10_10_10/0.55)]">
                    <ClipCard clip={c} />
                  </span>
                  <div className="flex flex-col gap-0.5">
                    <span className="text-[15px] font-semibold leading-[1.4] text-fg">{c.title}</span>
                    <span className="text-[13px] text-fg-subtle">{origin(c)}</span>
                  </div>
                </li>
              ))}
              <li className={`flex ${GALLERY.length % 2 ? "lg:translate-y-8" : ""}`}>
                <div className="flex aspect-[9/16] w-full flex-col justify-between gap-3 rounded-[10px] bg-orange-hi p-4 text-ink">
                  <span aria-hidden="true" className="text-[34px] font-bold leading-none md:text-[44px]">
                    &gt;
                  </span>
                  <div className="flex flex-col gap-3">
                    <span className="font-head text-[19px] font-bold leading-[1.35] tracking-[-0.02em] md:text-[24px]">
                      다음 영상은
                      <br />
                      내 영상으로
                    </span>
                    <Link href="/video" className={`${INK} h-11 px-4 text-[15px]`}>
                      숏폼 편집하기
                    </Link>
                  </div>
                </div>
              </li>
            </ul>
          </div>
        </section>

        <section aria-label="할 수 있는 일" className="scene grid lg:grid-cols-2">
          {FEATURES.map((f, i) =>
            f.tone === "cobalt" ? (
              <Reveal key={f.id} delay={i * 80} className="flex flex-col">
                {/* 흰 → 코발트 → 남색. 무대 카드 뒤에서 밝은 색이 코발트로 바뀐다. */}
                <div className="flex flex-col gap-3 bg-[linear-gradient(180deg,var(--color-cobalt-mist),#d3ddf9)] px-5 pb-8 pt-14 md:px-10 md:pt-20">
                  <h2 id={f.id} className="mega m-0 text-[clamp(30px,3.6vw,48px)] leading-[1.08] text-ink">
                    {f.title}
                  </h2>
                  <p className="m-0 max-w-[36em] leading-[1.7] text-fg-muted [text-wrap:pretty]">{f.desc}</p>
                </div>
                <div className="bg-[linear-gradient(180deg,#d3ddf9,var(--color-cobalt))] px-5 md:px-10">
                  <div className="glass flex min-h-[220px] items-center justify-center rounded-[12px] bg-white/80 px-5 py-8">{f.stage}</div>
                </div>
                <div className="scene-deep flex flex-1 flex-col gap-7 bg-[linear-gradient(180deg,var(--color-cobalt),var(--color-cobalt-deep))] px-5 pb-16 pt-8 md:px-10 md:pb-20">
                  <FeatureFacts f={f} />
                  <Link href={f.href} className={`${ON_DEEP} self-start`} aria-describedby={f.id}>
                    {f.cta}
                  </Link>
                </div>
              </Reveal>
            ) : (
              <Reveal
                key={f.id}
                delay={i * 80}
                className="relative isolate flex flex-col gap-7 overflow-hidden bg-[linear-gradient(180deg,var(--color-blush),var(--color-blush-hi))] px-5 py-14 md:px-10 md:py-20"
              >
                <Sticker kind="star" className="absolute right-6 top-8 -z-[1] size-14 text-bead md:right-10 md:size-20" />
                <span aria-hidden="true" className="absolute -bottom-10 -left-8 -z-[1] size-40 rounded-full bg-coral/80" />
                <div className="flex flex-col gap-3">
                  <h2 id={f.id} className="mega m-0 max-w-[12em] text-[clamp(30px,3.6vw,48px)] leading-[1.08] text-ink">
                    {f.title}
                  </h2>
                  <p className="m-0 max-w-[36em] leading-[1.7] text-fg-muted [text-wrap:pretty]">{f.desc}</p>
                </div>
                <div className="glass flex min-h-[220px] items-center justify-center rounded-[12px] px-5 py-8">{f.stage}</div>
                <FeatureFacts f={f} />
                <Link href={f.href} className={`${INK} self-start`} aria-describedby={f.id}>
                  {f.cta}
                </Link>
              </Reveal>
            ),
          )}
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
