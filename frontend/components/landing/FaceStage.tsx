import { cueCss, play, type Cue } from "@/components/landing/cue";

/**
 * 인물 선택 그림: 영상에서 찾은 얼굴 넷 가운데 주인공 하나에 코발트 테두리가 생기고, 나머지는 흐려진다. 한 바퀴 6초.
 * 얼굴은 도형이다. 설명용이라 화면 읽기 도구에는 숨긴다.
 */
const LOOP = 6;
const OUT: [number, number] = [5.45, 5.85];
const FACES = [
  { head: "#7d838d", body: "#4f555e" },
  { head: "#6b717b", body: "#3e434a" },
  { head: "#8a9099", body: "#565c65" },
  { head: "#5c616a", body: "#383c43" },
];
const HERO = 1; // 주인공 자리

const CUES: Cue[] = [
  ...FACES.map((_, i) => ({ name: `fpFace${i}`, at: 0.3 + i * 0.12, dur: 0.4, from: "translateY(12%) scale(0.96)" })),
  { name: "fpPick", at: 1.5, dur: 0.3, from: "scale(1.12)" },
  { name: "fpBlur", at: 2.3, dur: 0.5, from: "none" },
  { name: "fpTag", at: 2.6, dur: 0.3, from: "translateY(30%)" },
];
const CSS = CUES.map((c) => cueCss(c, LOOP, OUT)).join("");
const p = (name: string) => play(name, LOOP);

export function FaceStage() {
  return (
    <div aria-hidden="true" className="flex flex-col items-center gap-4 select-none">
      <style href="landing-face" precedence="default">
        {CSS}
      </style>
      <ul className="m-0 grid w-full max-w-[360px] list-none grid-cols-4 gap-2 p-0">
        {FACES.map((f, i) => (
          <li key={i} className="relative" style={p(`fpFace${i}`)}>
            <span className="relative block aspect-[3/4] overflow-hidden rounded-sm bg-media">
              <span className="absolute left-1/2 top-[22%] aspect-square w-[42%] -translate-x-1/2 rounded-full" style={{ background: f.head }} />
              <span className="absolute bottom-0 left-1/2 top-[62%] w-[84%] -translate-x-1/2 rounded-t-[999px]" style={{ background: f.body }} />
              {i !== HERO && (
                <span className="absolute inset-0 bg-media/40 backdrop-blur-[5px]" style={p("fpBlur")} />
              )}
            </span>
            {i === HERO && <span className="absolute -inset-[3px] rounded-[6px] border-2 border-accent-text" style={p("fpPick")} />}
          </li>
        ))}
      </ul>
      <span className="flex items-center gap-3 text-[13px] text-fg-muted" style={p("fpTag")}>
        <span className="font-semibold text-fg">주인공 1명</span>
        <span>나머지 얼굴 3개는 흐리게</span>
      </span>
    </div>
  );
}
