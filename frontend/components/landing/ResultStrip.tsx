import Link from "next/link";
import { GalleryCard } from "@/components/landing/GalleryCard";
import { CLIPS, originOf } from "@/components/landing/media";
import { ARROW, Icon, WRAP } from "@/components/landing/ui";

const ITEMS = [CLIPS.surfBelong, CLIPS.xianBurger, CLIPS.latte, CLIPS.skiRun, CLIPS.xianDumpling, CLIPS.latteScenes, CLIPS.skiMountain];

/**
 * 결과물 갤러리(개편 PR-B): 실제로 만든 결과물 일곱 장 + 마지막 칸 "다음은 내 영상" 카드로 여덟 칸을 채운다.
 * 1024px 이상은 한 줄 넷(두 줄), 그보다 좁으면 한 줄 둘(네 줄)이라 어느 폭에서도 끊기는 줄이 없다. 카드 아래 원본 출처는 그대로 둔다.
 */
export function ResultStrip() {
  return (
    <section aria-labelledby="results-title" className="py-24 md:py-32">
      <div className={`${WRAP} flex flex-col gap-10 md:gap-14`}>
        <div className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between md:gap-10">
          <h2 id="results-title" className="m-0 font-display text-display-section text-ink">
            CutPick이 실제로
            <br />
            만든 결과물
          </h2>
          <p className="m-0 max-w-[28em] text-[15px] leading-[1.7] text-fg-muted md:text-right">
            결과물에서 몇 초씩 잘라 소리 없이 보여 드려요. 숏폼 원본은 CC BY 영상이고 출처는 맨 아래에 적었어요.
          </p>
        </div>
        <ul className="m-0 grid list-none grid-cols-2 gap-3 p-0 sm:gap-4 lg:grid-cols-4 lg:gap-5">
          {ITEMS.map((c) => (
            <li key={c.name}>
              <GalleryCard clip={c} origin={originOf(c)} />
            </li>
          ))}
          <li>
            <Link
              href="/video"
              className="group flex h-full min-h-[240px] flex-col items-start justify-end gap-3 rounded-2xl border-2 border-dashed border-white/20 p-4 text-fg no-underline transition-colors duration-200 md:p-6 [@media(hover:hover)]:hover:border-accent"
            >
              <span className="font-display text-[clamp(24px,2.4vw,34px)] leading-[1.15] text-ink">
                다음은
                <br />내 영상 차례
              </span>
              <span className="text-[14px] leading-[1.6] text-fg-muted">긴 영상 하나 올리면 5~15분 뒤 숏폼이 나와요.</span>
              <span className="mt-1 inline-flex h-11 items-center gap-2 rounded-[10px] bg-accent px-4 text-[14px] font-bold text-accent-ink">
                숏폼 만들기
                <Icon d={ARROW} className="hot-nudge" />
              </span>
            </Link>
          </li>
        </ul>
      </div>
    </section>
  );
}
