/**
 * 첫 화면 뒤 장식: 코발트 빛 번짐 둘. 움직이지 않는다.
 * 밝은 컬러 섹션(.scene) 위에 깔고, 카드(glass)가 이 위에 놓인다. 장식이라 화면 읽기 도구에는 숨긴다.
 */
export function HeroBackdrop() {
  return (
    <div aria-hidden="true" className="pointer-events-none absolute inset-0 -z-10 overflow-hidden">
      <div className="absolute -right-[15%] -top-[25%] size-[70vmax] rounded-full bg-[radial-gradient(closest-side,rgb(110_139_255/0.35),transparent)]" />
      <div className="absolute -bottom-[30%] -left-[20%] size-[55vmax] rounded-full bg-[radial-gradient(closest-side,rgb(110_139_255/0.16),transparent)]" />
    </div>
  );
}
