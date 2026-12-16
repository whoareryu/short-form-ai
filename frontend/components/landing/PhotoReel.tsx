import Image from "next/image";
import { ClipCard } from "@/components/landing/ClipCard";
import { CLIPS } from "@/components/landing/media";

/** 사진 홍보 영상 예: 넣은 사진 넉 장(FLUX로 만든 가상 상품 사진)과 그 사진으로 나온 홍보 영상. */
export function PhotoReel() {
  return (
    <div className="flex w-full max-w-[440px] flex-col items-center gap-4">
      <div className="flex w-full items-center justify-center gap-4 md:gap-6">
        <ul aria-label="넣은 사진 4장" className="m-0 grid w-[48%] max-w-[176px] list-none grid-cols-2 gap-1.5 p-0">
          {[1, 2, 3, 4].map((i) => (
            <li key={i} className="relative overflow-hidden rounded-md border border-line">
              <Image src={`/landing/photo-latte-${i}.jpg`} alt="" width={400} height={533} sizes="(max-width: 640px) 64px, 100px" className="block h-auto w-full" />
              <span className="absolute left-1 top-1 grid size-4 place-items-center rounded-full bg-accent text-[10px] font-bold text-accent-ink">
                {i}
              </span>
            </li>
          ))}
        </ul>
        <svg aria-hidden="true" viewBox="0 0 16 16" className="size-5 flex-none text-fg-subtle" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
          <path d="M3 8h10M9 4l4 4-4 4" />
        </svg>
        <span className="block w-[38%] max-w-[140px]">
          <ClipCard clip={CLIPS.latte} compact />
        </span>
      </div>
      <span className="text-[13px] text-fg-subtle">사진은 AI로 만든 가상 상품이에요</span>
    </div>
  );
}
