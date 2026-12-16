/**
 * 인물 선택 그림(정지): 영상에서 찾은 얼굴 넷 가운데 주인공 하나에 파란 테두리, 나머지 셋은 흐리게.
 * 얼굴은 도형이다. 설명용이라 화면 읽기 도구에는 숨기고 옆 설명이 뜻을 전한다.
 */
const FACES = [
  { head: "#94a3b8", body: "#64748b" },
  { head: "#cbd5e1", body: "#94a3b8" },
  { head: "#a3b0c2", body: "#5b6b82" },
  { head: "#8391a6", body: "#475569" },
];
const HERO = 1; // 주인공 자리

export function FaceStage() {
  return (
    <div aria-hidden="true" className="flex w-full flex-col items-center gap-5 select-none">
      <ul className="m-0 grid w-full max-w-[360px] list-none grid-cols-4 gap-2.5 p-0">
        {FACES.map((f, i) => (
          <li key={i} className="relative">
            <span className="relative block aspect-[3/4] overflow-hidden rounded-lg bg-[#1f2937]">
              <span className="absolute left-1/2 top-[22%] aspect-square w-[42%] -translate-x-1/2 rounded-full" style={{ background: f.head }} />
              <span className="absolute bottom-0 left-1/2 top-[62%] w-[84%] -translate-x-1/2 rounded-t-[999px]" style={{ background: f.body }} />
              {i !== HERO && <span className="absolute inset-0 bg-media/40 backdrop-blur-[5px]" />}
            </span>
            {i === HERO && <span className="absolute -inset-[3px] rounded-[11px] border-2 border-accent" />}
          </li>
        ))}
      </ul>
      <span className="flex items-center gap-3 text-[13px] text-fg-muted">
        <span className="font-semibold text-fg">주인공 1명</span>
        <span>나머지 얼굴 3개는 흐리게</span>
      </span>
    </div>
  );
}
