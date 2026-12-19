import { LoopVideo } from "@/components/landing/LoopVideo";
import { BADGES, type Clip } from "@/components/landing/media";

/** 결과물 9:16 카드: 미리보기 영상, 왼쪽 위 배지, 오른쪽 아래 결과물 길이. 영상 위 글자는 늘 흰색이다(편집기 모니터처럼 늘 검다). */
export function ClipCard({ clip, eager, compact = false }: { clip: Clip; eager?: boolean; compact?: boolean }) {
  const badges = BADGES[clip.kind];
  return (
    <span className="relative block overflow-hidden rounded-xl border border-white/10 bg-media">
      <LoopVideo name={clip.name} eager={eager} />
      <span className="pointer-events-none absolute inset-x-0 top-0 flex flex-wrap gap-1 p-2">
        {(compact ? badges.slice(0, 1) : badges).map((b, i) => (
          <span
            key={b}
            className={`rounded-md px-1.5 py-1 text-[11px] font-bold leading-none ${i === 0 ? "bg-accent text-accent-ink" : "bg-black/60 text-white"}`}
          >
            {b}
          </span>
        ))}
      </span>
      <span className="pointer-events-none absolute bottom-2 right-2 rounded-md bg-black/60 px-1.5 py-1 font-mono text-[11px] leading-none tabular-nums text-white">
        {clip.length}
      </span>
    </span>
  );
}
