import Link from "next/link";
import type { CSSProperties } from "react";
import { AppHeader } from "@/components/AppHeader";
import { Logo } from "@/components/Logo";
import { FaceStage } from "@/components/landing/FaceStage";
import { GalleryCard } from "@/components/landing/GalleryCard";
import { HeroDeck } from "@/components/landing/HeroDeck";
import { INTRO_INIT, IntroSplash } from "@/components/landing/IntroPlayer";
import { Marker } from "@/components/landing/Marker";
import { CREDITS, GALLERY, type Clip } from "@/components/landing/media";
import { PhotoReel } from "@/components/landing/PhotoReel";
import { Steps } from "@/components/landing/Steps";
import { StickyCta } from "@/components/landing/StickyCta";
import { Reveal, Tilt } from "@/components/landing/Tilt";
import { SERVICE_DESCRIPTION, SERVICE_NAME } from "@/lib/brand";

// 첫 화면 본문 폭: 헤더(AppHeader contained)와 모든 섹션이 같은 왼쪽·오른쪽 가장자리를 쓴다.
const WRAP = "mx-auto w-full max-w-[1200px] px-5 md:px-10";
// 버튼 한 쌍: 주 버튼은 파랑 채움 + 흰 글자, 보조 버튼은 흰 바탕 + 선. 누르면 살짝 눌린다(150ms), 마우스가 있는 기기에서만 hover 색이 바뀐다.
const BTN =
  "inline-flex h-12 items-center justify-center gap-2 rounded-[10px] px-6 text-[15px] font-bold no-underline transition-[transform,background-color,border-color] duration-150 ease-[cubic-bezier(0.23,1,0.32,1)] active:scale-[0.97]";
const PRIMARY = `${BTN} bg-accent text-accent-ink shadow-[0_1px_2px_rgb(15_23_42/0.12)] [@media(hover:hover)]:hover:bg-accent-hover`;
const SECONDARY = `${BTN} border border-line-strong/50 bg-white text-fg [@media(hover:hover)]:hover:border-line-strong [@media(hover:hover)]:hover:bg-paper`;

/** 버튼 앞 작은 아이콘(16px, 선 1.6). 장식이라 화면 읽기 도구에는 숨긴다. */
function Icon({ d, className = "" }: { d: string; className?: string }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 16 16" className={`size-4 flex-none ${className}`} fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
      <path d={d} />
    </svg>
  );
}
// 가위(숏폼 편집), 사진(홍보 영상), 확인 표시(키워드)
const SCISSORS = "M5.5 5.5 13 13M5.5 10.5 13 3M4 6.5a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM4 13.5a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z";
const PHOTO = "M2.5 3.5h11v9h-11zM2.5 10.5l3-3 3 3 2-2 3 3M10.5 6.25a.75.75 0 1 0 0-.01";
const CHECK = "M3.5 8.5 6.5 11.5 12.5 4.5";
const UPLOAD = "M8 11V3M4.5 6.5 8 3l3.5 3.5M3 11.5V13h10v-1.5";
const CHEVRON = "M6 3.5 10.5 8 6 12.5";
const ARROW = "M3 8h10M9 4l4 4-4 4";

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
      <ol aria-label="진행 순서" className="m-0 flex list-none flex-wrap items-center gap-x-2 gap-y-1 p-0 text-[15px] font-semibold text-fg">
        {f.steps.map((s, j) => (
          <li key={s} className="flex items-center gap-2">
            {j > 0 && (
              <span className="text-fg-subtle">
                <Icon d={CHEVRON} />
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
      <AppHeader light contained />
      <main id="main" className="flex flex-col">
        {/* 첫 그리기 전에 인트로를 틀지 정한다(IntroPlayer). */}
        <script dangerouslySetInnerHTML={{ __html: INTRO_INIT }} />
        <IntroSplash />
        {/* 히어로: 흰 캔버스 왼쪽에 뱃지·제목·부제·입구 둘·키워드, 오른쪽에 어두운 스튜디오 창(HeroDeck). */}
        <section className="scene overflow-x-clip bg-white">
          <div className={`${WRAP} grid gap-12 pb-16 pt-10 md:pb-24 md:pt-16 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:items-center lg:gap-14 lg:pb-28 lg:pt-20`}>
            <div className="hero-enter flex flex-col items-start">
              <p className="m-0 inline-flex min-h-8 flex-wrap items-center gap-x-2.5 gap-y-1 rounded-full border border-line bg-paper px-3.5 py-1.5 text-[13px] leading-none">
                <span className="font-bold tracking-[-0.01em] text-fg">{SERVICE_NAME}</span>
                <span aria-hidden="true" className="h-3 w-px bg-line-strong/50" />
                <span className="font-medium text-fg-muted">컷픽 · AI 영상 제작·편집 서비스</span>
              </p>
              <h1 className="m-0 mt-6 text-title-hero text-ink md:mt-7">
                영상 제작부터
                <br />
                편집까지,
                <br />
                AI가 한 번에
              </h1>
              <p className="m-0 mt-5 max-w-[30em] text-[16px] leading-[1.7] text-fg-muted [text-wrap:pretty] md:mt-6 md:text-[18px]">
                긴 영상은 볼 만한 숏폼으로 다듬고, 사진 몇 장은 홍보 영상으로 만들어요. 구간 고르기, 얼굴 가리기, 자막과 음악까지 AI가
                알아서 해 드려요.
              </p>
              <div id="hero-cta" className="mt-8 flex w-full flex-col gap-3 min-[420px]:w-auto min-[420px]:flex-row md:mt-10">
                <Link href="/video" className={`${PRIMARY} min-[420px]:min-w-[11.5rem]`}>
                  <Icon d={SCISSORS} />
                  숏폼 편집하기
                </Link>
                <Link href="/photo" className={`${SECONDARY} min-[420px]:min-w-[11.5rem]`}>
                  <Icon d={PHOTO} />
                  홍보 영상 만들기
                </Link>
              </div>
              <ul aria-label="조건" className="m-0 mt-8 flex list-none flex-wrap gap-2 p-0 md:mt-10">
                {["숏폼 편집", "홍보 영상 제작", "자막·음악 자동"].map((t) => (
                  <li key={t} className="inline-flex h-8 items-center gap-1.5 rounded-full border border-line bg-white px-3 text-[13px] font-medium text-fg-muted">
                    <span className="text-accent-text">
                      <Icon d={CHECK} />
                    </span>
                    {t}
                  </li>
                ))}
              </ul>
            </div>
            <HeroDeck />
          </div>
        </section>

        <Steps />

        {/* 실제로 만든 영상: 흰 캔버스 위 어두운 9:16 카드 일곱 장과 "내 영상으로" 카드 한 장. 넓은 화면 4열 2행, 좁은 화면 2열. */}
        <section aria-labelledby="gallery-title" className="scene overflow-x-clip bg-white">
          <div className={`${WRAP} flex flex-col gap-10 py-20 md:gap-12 md:py-28`}>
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
            {/* 화면에 들어올 때 카드가 뒤로 누운 자세에서 60ms 간격으로 일어선다(한 번). */}
            <Reveal as="ul" replay={false} threshold={0.1} className="m-0 grid list-none grid-cols-2 gap-3 p-0 md:grid-cols-4 md:gap-5">
              {GALLERY.map((c, i) => (
                <li key={c.name} className="rv-card" style={{ "--d": `${i * 60}ms` } as CSSProperties}>
                  <GalleryCard clip={c} origin={origin(c)} />
                </li>
              ))}
              <li className="rv-card" style={{ "--d": `${GALLERY.length * 60}ms` } as CSSProperties}>
                {/* 내 영상 카드: 호버·포커스하면 떠오르며 기울고, 업로드 아이콘이 한 번 튀고, 버튼 화살표가 앞으로 민다. */}
                <Tilt className="h-full rounded-2xl" bodyClassName="flex h-full min-h-[18rem] flex-col gap-4 border border-accent/15 bg-[#e9effd] p-3 md:p-4">
                  {/* 업로드 칸 모양(장식): 이 카드가 "영상 올리기"로 이어진다는 표시 */}
                  <div className="flex flex-1 flex-col items-center justify-center gap-3 rounded-xl border-[1.5px] border-dashed border-accent/35 bg-white/70 px-3 py-6 text-center">
                    <span aria-hidden="true" className="hot-bob grid size-11 place-items-center rounded-full bg-accent-soft text-accent-text">
                      <Icon d={UPLOAD} />
                    </span>
                    <span className="flex flex-col gap-1">
                      <span className="text-[14px] font-semibold text-fg">긴 영상 올리기</span>
                      <span className="text-[12px] text-fg-muted">10분 이하 · 1080p 이하</span>
                    </span>
                  </div>
                  <div className="flex flex-col gap-3 px-1 pb-1">
                    <p className="m-0 font-head text-[18px] font-bold leading-[1.3] tracking-[-0.02em] text-ink md:text-[20px]">
                      다음 영상은
                      <br />
                      내 영상으로
                    </p>
                    <Link href="/video" className={`${PRIMARY} h-11 w-full whitespace-nowrap px-3 text-[14px]`}>
                      숏폼 편집하기
                      <Icon d={ARROW} className="hot-nudge" />
                    </Link>
                  </div>
                </Tilt>
              </li>
            </Reveal>
          </div>
        </section>

        {/* 할 수 있는 일: 흰 카드 둘을 나란히. 그림은 같은 높이의 어두운 스튜디오 프레임에, 진행 순서·조건·버튼은 두 카드 모두 아래에 맞춘다. */}
        <section aria-label="할 수 있는 일" className="scene overflow-x-clip bg-paper">
          <div className={`${WRAP} flex flex-col gap-10 py-20 md:gap-12 md:py-28`}>
            <Marker n="04" tc="00:00:34:06">
              할 수 있는 일
            </Marker>
            <div className="grid gap-5 lg:grid-cols-2">
              {FEATURES.map((f) => (
                <article key={f.id} className="flex flex-col gap-7 rounded-2xl border border-line bg-white p-5 md:p-8">
                  <div className="flex flex-col gap-3">
                    <h2 id={f.id} className="m-0 max-w-[16em] text-title-sub text-ink">
                      {f.title}
                    </h2>
                    <p className="m-0 max-w-[36em] leading-[1.7] text-fg-muted [text-wrap:pretty]">{f.desc}</p>
                  </div>
                  {/* 그림 판: 마우스를 따라 최대 4deg 기울고 10px 앞으로 나온다. 그림은 들어올 때 한 번, 올릴 때마다 다시 움직인다. */}
                  <Tilt kind="stage" className="rounded-xl" bodyClassName="deck flex h-[340px] items-center justify-center overflow-hidden border border-white/10 px-5 py-6">
                    {f.stage}
                  </Tilt>
                  <div className="mt-auto flex flex-col gap-5 border-t border-line pt-6">
                    <FeatureFacts f={f} />
                    <Link href={f.href} data-cta-hide="" className={`${PRIMARY} self-start`} aria-describedby={f.id}>
                      {f.cta}
                    </Link>
                  </div>
                </article>
              ))}
            </div>
          </div>
        </section>
      </main>

      {/* 꼬리: 영상 출처는 오프화이트 상자 하나, 그 아래 구분선 뒤에 로고·설명·약관 링크. */}
      <footer id="site-footer" className="scene border-t border-line bg-white">
        <div className={`${WRAP} flex flex-col gap-10 pb-12 pt-14 md:pt-16`}>
          <section aria-labelledby="credits-title" className="grid gap-4 rounded-2xl border border-line bg-paper p-5 text-[13px] leading-[1.65] text-fg-muted md:grid-cols-[11rem_minmax(0,1fr)] md:gap-8 md:p-7">
            <h2 id="credits-title" className="m-0 text-[14px] font-bold text-fg">
              영상 출처
            </h2>
            <div className="flex flex-col gap-4">
              <p className="m-0 max-w-[62em]">
                숏폼 예시는 아래 CC BY 영상으로 CutPick이 만든 결과물을 잘라 쓴 것이에요(모르는 행인이 크게 나오는 장면은 뺐어요). 원작자와 영상에 감사드려요. 원작자가 CutPick을 추천한 것은 아니에요. 내려 달라고 하시면 바로 내릴게요.
              </p>
              <ul className="m-0 flex list-none flex-col divide-y divide-line border-y border-line p-0">
                {Object.values(CREDITS).map((c) => (
                  <li key={c.url} className="flex flex-col gap-0.5 py-2.5 md:flex-row md:items-baseline md:justify-between md:gap-6">
                    <a href={c.url} target="_blank" rel="noopener noreferrer" className="min-w-0 font-medium text-fg underline decoration-line-strong/60 underline-offset-[3px] [@media(hover:hover)]:hover:decoration-fg">
                      {c.title}
                    </a>
                    <span className="flex flex-none items-center gap-2 text-fg-muted">
                      {c.author}
                      <span className="rounded-full border border-line bg-white px-2 py-0.5 text-[12px] font-medium leading-none text-fg-muted">{c.license}</span>
                    </span>
                  </li>
                ))}
              </ul>
              <p className="m-0 max-w-[62em]">
                홍보 영상 예시의 군밤 크림 라떼와 가게 이름은 실제로 팔지 않는 가상 상품이고, 사진은 AI(FLUX)로 만든 예시예요.
              </p>
            </div>
          </section>
          <div className="flex flex-col gap-4 border-t border-line pt-8 md:flex-row md:items-center md:justify-between md:gap-10">
            <div className="flex flex-col gap-2">
              <Logo small />
              <p className="m-0 text-sm text-fg-muted">{SERVICE_DESCRIPTION}</p>
            </div>
            <nav aria-label="약관과 정책" className="-ml-2 flex items-center md:ml-0 md:-mr-2">
              <Link href="/terms" className="inline-flex h-11 items-center px-2 text-sm text-fg-muted underline-offset-[3px] [@media(hover:hover)]:hover:text-fg [@media(hover:hover)]:hover:underline">
                이용 약관
              </Link>
              <span aria-hidden="true" className="h-3 w-px bg-line" />
              <Link href="/privacy" className="inline-flex h-11 items-center px-2 text-sm font-semibold text-fg underline-offset-[3px] [@media(hover:hover)]:hover:underline">
                개인정보처리방침
              </Link>
            </nav>
          </div>
        </div>
      </footer>
      <StickyCta />
    </>
  );
}
