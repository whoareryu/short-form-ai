import Link from "next/link";
import { AppHeader } from "@/components/AppHeader";
import { Logo, LogoMark } from "@/components/Logo";
import { ClipCard } from "@/components/landing/ClipCard";
import { FaceStage } from "@/components/landing/FaceStage";
import { HeroDeck } from "@/components/landing/HeroDeck";
import { INTRO_INIT, IntroSplash } from "@/components/landing/IntroPlayer";
import { Marker } from "@/components/landing/Marker";
import { CREDITS, GALLERY, type Clip } from "@/components/landing/media";
import { PhotoReel } from "@/components/landing/PhotoReel";
import { PlayInView } from "@/components/landing/PlayInView";
import { Steps } from "@/components/landing/Steps";
import { StickyCta } from "@/components/landing/StickyCta";
import { SERVICE_DESCRIPTION, SERVICE_NAME } from "@/lib/brand";

// 버튼 한 쌍: 주 버튼은 코발트 채움 + 흰 글자, 보조 버튼은 흰 바탕 + 선. 누르면 살짝 눌린다(160ms), 마우스가 있는 기기에서만 hover 색이 바뀐다.
const BTN = "inline-flex h-12 items-center justify-center rounded-md px-6 text-base font-bold no-underline transition-[transform,background-color,border-color] duration-150 ease-[cubic-bezier(0.23,1,0.32,1)] active:scale-[0.97]";
const PRIMARY = `${BTN} bg-accent text-accent-ink [@media(hover:hover)]:hover:bg-accent-hover`;
const SECONDARY = `${BTN} border border-line-strong bg-white text-fg [@media(hover:hover)]:hover:border-fg`;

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
  },
] as const;

/** 갤러리 카드 아래 한 줄: 남의 영상이면 원작자, 홍보 영상이면 가상 상품 표시. */
const origin = (c: Clip) => (c.source ? `원본 ${CREDITS[c.source].author}` : "가상 상품 · AI 예시");

/** 기능 칸 아래 진행 순서와 조건 줄. */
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
        {/* 히어로: 종이색 바탕 왼쪽에 제목과 입구, 오른쪽에 어두운 편집기 판(HeroDeck). 두 바탕의 대비가 화면의 축이다. */}
        <section className="scene bg-paper">
          <div className="mx-auto grid w-full max-w-[1320px] gap-10 px-5 pb-16 pt-10 md:px-10 md:pb-24 md:pt-16 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:items-center lg:gap-14">
            <div className="flex flex-col gap-7">
              <p className="m-0 flex items-center gap-3">
                <span aria-hidden="true" className="flex">
                  <LogoMark small />
                </span>
                <span className="relative font-head text-[19px] font-bold leading-none tracking-[-0.03em]">
                  <span className="brand-wipe inline-block">{SERVICE_NAME}</span>
                  <span aria-hidden="true" className="brand-head pointer-events-none absolute -inset-y-1.5 inset-x-0">
                    <span className="absolute inset-y-0 left-0 w-0.5 bg-brand-text" />
                  </span>
                </span>
                <span className="text-[15px] font-semibold text-fg-muted">컷픽 · AI 영상 제작·편집 서비스</span>
              </p>
              <h1 className="m-0 text-title-hero text-ink">
                영상 제작부터
                <br />
                편집까지,
                <br />
                AI가 한 번에
              </h1>
              <p className="m-0 max-w-[30em] text-[16px] leading-[1.7] text-fg-muted [text-wrap:pretty] md:text-[17px]">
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
                {["숏폼 편집", "홍보 영상 제작", "자막·음악 자동"].map((t) => (
                  <li key={t} className="flex items-center gap-2">
                    <span aria-hidden="true" className="size-1 rounded-full bg-fg-subtle" />
                    {t}
                  </li>
                ))}
              </ul>
            </div>
            <HeroDeck />
          </div>
        </section>

        <Steps />

        {/* 실제로 만든 영상: 어두운 미디어 빈. 넓은 화면에서는 필름스트립처럼 한 줄 여덟 칸이다. */}
        <section aria-labelledby="gallery-title" className="scene bg-paper">
          <div className="mx-auto flex w-full max-w-[1320px] flex-col gap-10 px-5 py-16 md:px-10 md:py-24">
            <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between md:gap-10">
              <div className="flex flex-col gap-4">
                <Marker n="03" tc="00:00:21:12">
                  결과물
                </Marker>
                <h2 id="gallery-title" className="m-0 text-title-page text-ink">
                  CutPick이 실제로 만든 영상
                </h2>
              </div>
              <p className="m-0 max-w-[30em] leading-[1.7] text-fg-muted [text-wrap:pretty]">
                손대지 않은 결과물에서 몇 초씩 잘라 소리 없이 보여 드려요. 숏폼의 원본 영상은 페이지 아래에 출처를 적었어요.
              </p>
            </div>
            <div className="deck overflow-hidden rounded-[14px]">
              <div aria-hidden="true" className="flex items-center justify-between border-b border-line px-4 py-2.5 text-[13px]">
                <span className="font-semibold text-fg-muted">미디어 빈</span>
                <span className="font-mono tabular-nums text-fg-subtle">{String(GALLERY.length).padStart(2, "0")}</span>
              </div>
              <ul className="m-0 grid list-none grid-cols-2 gap-x-3 gap-y-6 p-3 md:grid-cols-4 md:p-4 lg:grid-cols-8 lg:gap-x-3">
                {GALLERY.map((c) => (
                  <li key={c.name} className="flex flex-col gap-2.5">
                    <ClipCard clip={c} />
                    <div className="flex flex-col gap-0.5 px-0.5">
                      <span className="text-[14px] font-semibold leading-[1.4] text-fg">{c.title}</span>
                      <span className="text-[13px] text-fg-subtle">{origin(c)}</span>
                    </div>
                  </li>
                ))}
                <li className="flex">
                  <div className="flex aspect-[9/16] w-full flex-col justify-end gap-3 rounded-md border border-dashed border-line-strong p-3">
                    <span className="font-head text-[17px] font-bold leading-[1.35] tracking-[-0.02em] text-fg">
                      다음 영상은
                      <br />
                      내 영상으로
                    </span>
                    <Link href="/video" className={`${PRIMARY} h-11 whitespace-nowrap px-2 text-[14px]`}>
                      숏폼 편집하기
                    </Link>
                  </div>
                </li>
              </ul>
            </div>
          </div>
        </section>

        {/* 할 수 있는 일: 편집기의 두 패널처럼 한 판을 세로선으로 나눈다. 그림은 각 패널 안 어두운 모니터에 둔다. */}
        <section aria-label="할 수 있는 일" className="scene bg-paper">
          <div className="mx-auto flex w-full max-w-[1320px] flex-col gap-8 px-5 pb-20 md:px-10 md:pb-28">
            <Marker n="04" tc="00:00:34:06">
              할 수 있는 일
            </Marker>
            <div className="panel grid overflow-hidden rounded-[14px] lg:grid-cols-2">
              {FEATURES.map((f, i) => {
                const body = (
                  <>
                    <div className="flex flex-col gap-3">
                      <h2 id={f.id} className="m-0 max-w-[16em] text-title-sub text-ink">
                        {f.title}
                      </h2>
                      <p className="m-0 max-w-[36em] leading-[1.7] text-fg-muted [text-wrap:pretty]">{f.desc}</p>
                    </div>
                    <div className="deck flex min-h-[240px] items-center justify-center rounded-[10px] px-5 py-8 lg:flex-1">{f.stage}</div>
                    <FeatureFacts f={f} />
                    <Link href={f.href} className={`${PRIMARY} self-start`} aria-describedby={f.id}>
                      {f.cta}
                    </Link>
                  </>
                );
                const cls = `flex flex-col gap-7 p-5 md:p-10 ${i > 0 ? "border-t border-line lg:border-l lg:border-t-0" : ""}`;
                // 영상 편집 칸의 설명 그림(FaceStage)은 화면에 들어오면 한 번 재생한다.
                return f.id === "shorts" ? (
                  <PlayInView key={f.id} className={cls}>
                    {body}
                  </PlayInView>
                ) : (
                  <div key={f.id} className={cls}>
                    {body}
                  </div>
                );
              })}
            </div>
          </div>
        </section>
      </main>

      {/* 꼬리: 종이색 바탕 위 선 하나로 나눈다. */}
      <footer className="scene border-t border-line bg-paper">
        <div className="mx-auto flex max-w-[1320px] flex-col gap-6 px-5 pb-28 pt-12 md:px-10">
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
