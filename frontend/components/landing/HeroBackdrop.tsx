/**
 * 첫 화면 뒤 장식: 코발트 위 짙은 남색 번짐 둘. 움직이지 않는다.
 * 바탕보다 어두운 쪽으로만 번져서 흰 글자 대비를 떨어뜨리지 않는다. 장식이라 화면 읽기 도구에는 숨긴다.
 */
export function HeroBackdrop() {
  return (
    <div aria-hidden="true" className="pointer-events-none absolute inset-0 -z-10 overflow-hidden">
      <div className="absolute -right-[15%] -top-[25%] size-[70vmax] rounded-full bg-[radial-gradient(closest-side,rgb(7_26_92/0.35),transparent)]" />
      <div className="absolute -bottom-[30%] -left-[20%] size-[55vmax] rounded-full bg-[radial-gradient(closest-side,rgb(7_26_92/0.22),transparent)]" />
    </div>
  );
}
