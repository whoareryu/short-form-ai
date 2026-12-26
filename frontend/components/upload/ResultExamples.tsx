import Link from "next/link";
import type { CategorySlug } from "@/components/landing/categories";
import { CLIPS, type Clip } from "@/components/landing/media";
import { PlannedStage } from "@/components/landing/PlannedStage";

const IMG = "block aspect-[9/16] w-full rounded-lg border border-line bg-media object-cover";

/** 결과물 표지 한 장과 제목·길이. 그림은 늦게 불러온다(loading="lazy"). */
function Poster({ clip, label }: { clip: Clip; label: string }) {
  return (
    <li className="flex min-w-0 max-w-[150px] flex-1 flex-col gap-2">
      <img src={`/landing/${clip.name}.jpg`} alt="" width={540} height={960} loading="lazy" decoding="async" className={IMG} />
      <span className="flex flex-col gap-0.5">
        <span className="line-clamp-2 text-[13px] font-semibold leading-[1.4] text-fg">{clip.title}</span>
        <span className="font-mono text-[11px] tabular-nums text-fg-subtle">
          {label} · {clip.length}
        </span>
      </span>
    </li>
  );
}

const NOTE: Record<CategorySlug, string> = {
  shorts: "CutPick이 실제로 만든 숏폼이에요. 원본 영상 출처는 맨 아래에 있어요.",
  marketing: "가상 상품 사진 넉 장으로 만든 AI 예시예요.",
  vlog: "아직 실제 예시가 없어서, 받게 될 구성을 그려 뒀어요.",
  travel: "아직 실제 예시가 없어서, 받게 될 구성을 그려 뒀어요.",
};

/**
 * 업로드 영역 아래 "이렇게 나와요" 줄(2026-12-27 개편 PR-C). 무엇을 받는지 올리기 전에 보여 준다.
 * 숏폼은 실제 결과물 표지 셋, 마케팅 영상은 넣은 사진 → 홍보 영상 표지, 브이로그·여행일지는 실제 예시가 없어 구성 그림(PlannedStage)이다.
 * 가짜 결과물은 두지 않는다. 그림은 모두 늦게 불러오고(loading="lazy"), 영상은 틀지 않는다. 더 보기는 카테고리 화면(/c/<slug>)으로 간다.
 */
export function ResultExamples({ slug }: { slug: CategorySlug }) {
  return (
    <section aria-labelledby="result-examples" className="flex flex-col gap-4 rounded-2xl border border-line bg-surface p-4 md:p-5">
      <div className="flex items-baseline justify-between gap-3">
        <h2 id="result-examples" className="m-0 text-[17px] font-bold tracking-[-0.02em] text-fg">
          이렇게 나와요
        </h2>
        <Link href={`/c/${slug}`} className="inline-flex min-h-11 items-center text-[14px] font-medium text-fg-muted underline decoration-line-strong underline-offset-[3px] [@media(hover:hover)]:hover:text-fg">
          {slug === "shorts" || slug === "marketing" ? "예시 더 보기" : "자세히 보기"}
        </Link>
      </div>

      {slug === "shorts" && (
        <ul className="m-0 flex list-none gap-3 p-0">
          {[CLIPS.xianDumpling, CLIPS.skiRun, CLIPS.xianBurger].map((c) => (
            <Poster key={c.name} clip={c} label="숏폼" />
          ))}
        </ul>
      )}

      {slug === "marketing" && (
        <div className="flex items-center gap-3">
          <figure className="m-0 flex w-[34%] flex-none flex-col gap-2">
            <ul aria-label="넣은 사진 4장" className="m-0 grid list-none grid-cols-2 gap-1 p-0">
              {[1, 2, 3, 4].map((n) => (
                <li key={n}>
                  <img src={`/landing/photo-latte-${n}.jpg`} alt="" width={400} height={533} loading="lazy" decoding="async" className="block aspect-[3/4] w-full rounded-md object-cover" />
                </li>
              ))}
            </ul>
            <figcaption className="text-[13px] font-semibold text-fg">넣은 사진 4장</figcaption>
          </figure>
          <svg aria-hidden="true" viewBox="0 0 16 16" className="size-5 flex-none text-fg-subtle" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
            <path d="M3 8h10M9 4l4 4-4 4" />
          </svg>
          <ul className="m-0 flex min-w-0 flex-1 list-none gap-3 p-0">
            <Poster clip={CLIPS.latte} label="홍보 영상" />
            <Poster clip={CLIPS.latteScenes} label="장면" />
          </ul>
        </div>
      )}

      {(slug === "vlog" || slug === "travel") && (
        <div className="deck flex items-center justify-center rounded-xl py-6">
          <PlannedStage kind={slug} size="md" />
        </div>
      )}

      <p className="m-0 text-[13px] leading-[1.6] text-fg-subtle">{NOTE[slug]}</p>
    </section>
  );
}
