import { GalleryCard } from "@/components/landing/GalleryCard";
import { CLIPS, originOf } from "@/components/landing/media";
import { WRAP } from "@/components/landing/ui";

const ITEMS = [CLIPS.surfBelong, CLIPS.xianBurger, CLIPS.latte, CLIPS.skiRun, CLIPS.xianDumpling, CLIPS.skiMountain, CLIPS.latteScenes];

/**
 * 결과물 띠(시안 A): 실제로 만든 결과물 카드를 화면 가운데에 모아 보여 준다.
 * - md 이상: 제목·설명과 카드를 가운데 정렬한 격자(한 줄 4장, 남은 줄도 가운데).
 * - 좁은 화면: 옆으로 넘겨 보고, 첫 카드와 마지막 카드 바깥 여백은 본문 여백(1.25rem)으로 같다.
 */
export function ResultStrip() {
  return (
    <section aria-labelledby="results-title" className="py-20 md:py-28">
      <div className={`${WRAP} flex flex-col gap-10`}>
        <div className="flex flex-col items-center gap-3 text-center">
          <h2 id="results-title" className="m-0 text-title-page text-ink">
            CutPick이 실제로 만든
            <br />
            결과물이에요
          </h2>
          <p className="m-0 max-w-[34em] text-[15px] leading-[1.7] text-fg-muted">
            결과물에서 몇 초씩 잘라 소리 없이 보여 드려요. 숏폼 원본은 CC BY 영상이고 출처는 아래에 적었어요.
          </p>
        </div>
        <ul className="-mx-5 my-0 flex list-none snap-x snap-mandatory scroll-px-5 gap-4 overflow-x-auto px-5 pb-4 [scrollbar-width:none] md:mx-0 md:flex-wrap md:justify-center md:gap-5 md:overflow-visible md:px-0 md:pb-0">
          {ITEMS.map((c) => (
            <li
              key={c.name}
              className="w-[46%] flex-none snap-start min-[480px]:w-[36%] md:w-[calc((100%-3.75rem)/4)] md:max-w-[240px]"
            >
              <GalleryCard clip={c} origin={originOf(c)} />
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
