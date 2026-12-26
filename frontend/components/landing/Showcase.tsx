import Link from "next/link";
import { LoopVideo } from "@/components/landing/LoopVideo";
import { CLIPS } from "@/components/landing/media";
import { WRAP } from "@/components/landing/ui";
import { Scribble } from "@/components/ui/Mark";

const SIDES = [CLIPS.skiRun, CLIPS.surfBelong];

/**
 * 큰 쇼케이스(개편 R3): 실제 결과 숏폼 하나를 가운데 크게, 양옆은 작게(포스터). 가운데 영상 아래에 입력창 모양 카드
 * ("이 영상, 숏폼으로 만들어 줘" + [만들기])를 걸쳐 둔다. 카드 전체가 올리기 화면(/video) 링크 하나다.
 * 실제 입력은 /video 화면의 "숏폼 지시 문장"(선택) 칸에서 한다.
 */
export function Showcase() {
  return (
    <section aria-labelledby="showcase-title" className="overflow-x-clip pb-24 md:pb-32">
      <div className={`${WRAP} flex flex-col items-center gap-12 md:gap-16`}>
        <div className="flex flex-col items-center gap-4 text-center">
          <h2 id="showcase-title" className="m-0 font-display text-display-section text-ink">
            원하는 쪽을 한 줄로 적으면,
            <br />
            <Scribble>그쪽으로</Scribble> 골라요
          </h2>
          <p className="m-0 max-w-[32em] text-[15px] leading-[1.7] text-fg-muted md:text-[16px]">
            &ldquo;웃긴 장면 위주로&rdquo;, &ldquo;30초 안팎으로&rdquo;처럼 적어 두면 거기에 맞춰 구간을 골라요. 안 적어도 돼요.
          </p>
        </div>

        <div className="relative flex w-full items-center justify-center gap-4 md:gap-8">
          {SIDES.map((c, i) => (
            <div
              key={c.name}
              aria-hidden="true"
              className={`w-[30%] max-w-[220px] flex-none overflow-hidden rounded-2xl opacity-60 ring-1 ring-white/10 ${i === 0 ? "order-1 -rotate-[4deg]" : "order-3 rotate-[4deg]"}`}
            >
              <img src={`/landing/${c.name}.jpg`} alt="" width={540} height={960} loading="lazy" decoding="async" className="block aspect-[9/16] w-full object-cover" />
            </div>
          ))}
          <figure className="order-2 m-0 w-[44%] max-w-[340px] flex-none">
            <div className="overflow-hidden rounded-3xl shadow-[0_40px_80px_-30px_rgb(0_0_0/0.9)] ring-1 ring-white/15">
              <LoopVideo name={CLIPS.xianBurger.name} />
            </div>
            <figcaption className="mt-3 text-center text-[13px] text-fg-subtle">
              CutPick이 만든 숏폼 · {CLIPS.xianBurger.title}
            </figcaption>
          </figure>

          {/* 입력창 모양 카드: 가운데 영상 아래쪽에 걸친다 */}
          <Link
            href="/video"
            className="group absolute bottom-[12%] left-1/2 flex w-[min(560px,calc(100%-0.5rem))] -translate-x-1/2 items-center gap-3 rounded-2xl border border-white/15 bg-surface/95 p-2 pl-5 text-left no-underline shadow-[0_24px_60px_-20px_rgb(0_0_0/0.9)] backdrop-blur-md"
          >
            <span className="min-w-0 flex-1 truncate text-[15px] text-fg md:text-[17px]">
              이 영상, 숏폼으로 만들어 줘
              <span aria-hidden="true" className="sc-caret ml-0.5 inline-block h-[1.1em] w-0.5 translate-y-[0.15em] bg-accent" />
            </span>
            <span className="inline-flex h-11 flex-none items-center rounded-xl bg-accent px-5 text-[15px] font-bold text-accent-ink transition-[transform,background-color] duration-150 group-active:scale-[0.97] [@media(hover:hover)]:group-hover:bg-accent-hover">
              만들기
            </span>
          </Link>
        </div>
      </div>
    </section>
  );
}
