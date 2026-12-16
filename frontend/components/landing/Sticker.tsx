/**
 * 컬러 섹션의 스티커 도형(장식). burst = 빛살(✺), star = 네 갈래 별(✦). 글꼴마다 모양이 달라지지 않게 SVG로 그린다.
 * 색은 currentColor(text-*), 크기는 className으로 정한다. 화면 읽기 도구에는 숨긴다.
 */
const BURST = "50.0,0.0 54.7,26.5 69.1,3.8 63.3,30.0 85.4,14.6 70.0,36.7 96.2,30.9 73.5,45.3 100.0,50.0 73.5,54.7 96.2,69.1 70.0,63.3 85.4,85.4 63.3,70.0 69.1,96.2 54.7,73.5 50.0,100.0 45.3,73.5 30.9,96.2 36.7,70.0 14.6,85.4 30.0,63.3 3.8,69.1 26.5,54.7 0.0,50.0 26.5,45.3 3.8,30.9 30.0,36.7 14.6,14.6 36.7,30.0 30.9,3.8 45.3,26.5";
const STAR = "M50 0C54 36 64 46 100 50C64 54 54 64 50 100C46 64 36 54 0 50C36 46 46 36 50 0Z";

export function Sticker({ kind, className = "" }: { kind: "burst" | "star"; className?: string }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 100 100" className={`pointer-events-none ${className}`} fill="currentColor">
      {kind === "burst" ? <polygon points={BURST} /> : <path d={STAR} />}
    </svg>
  );
}
