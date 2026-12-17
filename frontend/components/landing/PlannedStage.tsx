/**
 * 준비 중인 카테고리(브이로그, 여행일지)의 결과 구성 그림: 왼쪽 9:16 영상 자리, 오른쪽 일기 종이. 실제 결과물이 아니라 받게 될 모양을 그린 도형이다.
 * 영상 자리 안은 브이로그면 하루의 조각들이 이어지는 막대, 여행일지면 점선 경로와 핀이다. 일기 종이는 글 줄만 긋고 글은 쓰지 않는다(지어낸 예시 글을 두지 않는다).
 * 어두운 판(.deck) 위에 둔다. lg는 카테고리 화면, md는 첫 화면 카테고리 줄, sm은 첫 화면 타일.
 */
export function PlannedStage({ kind, size = "lg" }: { kind: "vlog" | "travel"; size?: "sm" | "md" | "lg" }) {
  const lg = size !== "sm";
  const frame = { sm: "w-[64px]", md: "w-[92px]", lg: "w-[132px] md:w-[150px]" }[size];
  const paper = { sm: "w-[72px] gap-1.5 p-2", md: "w-[112px] gap-2 p-3", lg: "w-[150px] gap-2.5 p-4 md:w-[170px]" }[size];
  return (
    <div
      role="img"
      aria-label={kind === "vlog" ? "받게 될 구성: 브이로그 영상 한 편과 일기 한 편" : "받게 될 구성: 여행 영상 한 편과 여행 일기"}
      className={`flex items-center justify-center ${size === "lg" ? "gap-5 md:gap-7" : size === "md" ? "gap-4" : "gap-3"}`}
    >
      <figure className={`m-0 flex flex-col items-center ${lg ? "gap-3" : "gap-2"}`}>
        <div className={`relative aspect-[9/16] overflow-hidden rounded-lg border border-dashed border-white/30 bg-white/[0.04] ${frame}`}>
          {kind === "vlog" ? (
            <div className={`absolute inset-x-[14%] bottom-[14%] flex flex-col ${lg ? "gap-1.5" : "gap-1"}`}>
              {[0.9, 0.55, 0.75, 0.4].map((w, i) => (
                <span key={i} className={`block rounded-sm ${lg ? "h-2" : "h-1"} ${i === 1 ? "bg-cobalt-hi/80" : "bg-white/25"}`} style={{ width: `${w * 100}%` }} />
              ))}
            </div>
          ) : (
            <svg aria-hidden="true" viewBox="0 0 90 160" className="absolute inset-0 size-full" fill="none">
              <path d="M18 132 C 30 104, 64 112, 58 84 S 34 52, 66 30" stroke="rgb(255 255 255 / 0.35)" strokeWidth="2" strokeDasharray="4 5" strokeLinecap="round" />
              <circle cx="18" cy="132" r="4" fill="rgb(255 255 255 / 0.45)" />
              <circle cx="58" cy="84" r="4" fill="rgb(255 255 255 / 0.45)" />
              <path d="M66 18a8 8 0 0 1 8 8c0 6-8 14-8 14s-8-8-8-14a8 8 0 0 1 8-8Z" fill="#60a5fa" />
              <circle cx="66" cy="26" r="2.6" fill="#111827" />
            </svg>
          )}
        </div>
        <figcaption className={`font-semibold text-fg-muted ${lg ? "text-[13px]" : "text-[11px]"}`}>영상</figcaption>
      </figure>
      <span aria-hidden="true" className={`font-mono font-semibold text-fg-subtle ${lg ? "text-xl" : "text-sm"}`}>
        +
      </span>
      <figure className={`m-0 flex flex-col items-center ${lg ? "gap-3" : "gap-2"}`}>
        <div className={`flex aspect-[3/4] flex-col rounded-lg bg-[#f6f3ec] shadow-[0_10px_30px_-12px_rgb(0_0_0/0.6)] ${paper}`}>
          <span className={`block rounded-sm bg-[#1f2937]/70 ${lg ? "h-2.5 w-1/2" : "h-1.5 w-1/2"}`} />
          {(kind === "travel" ? [1, 0.85, 0, 1, 0.7, 0.9] : [1, 0.9, 0.95, 0.6, 1, 0.8]).map((w, i) =>
            w === 0 ? (
              <span key={i} className={`block rounded-sm bg-[#2563eb]/50 ${lg ? "mt-1 h-2 w-1/3" : "mt-0.5 h-1 w-1/3"}`} />
            ) : (
              <span key={i} className={`block rounded-sm bg-[#1f2937]/20 ${lg ? "h-1.5" : "h-1"}`} style={{ width: `${w * 100}%` }} />
            ),
          )}
        </div>
        <figcaption className={`font-semibold text-fg-muted ${lg ? "text-[13px]" : "text-[11px]"}`}>{kind === "vlog" ? "일기" : "여행 일기"}</figcaption>
      </figure>
    </div>
  );
}
