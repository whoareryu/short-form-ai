import type { CSSProperties, ReactNode } from "react";
import { Marker } from "@/components/landing/Marker";
import { Reveal, Tilt } from "@/components/landing/Tilt";
import { HERO } from "@/components/landing/media";

/**
 * 숏폼이 만들어지는 순서. 앱의 네 단계(업로드 → 인물 선택 → 자막 검토 → 결과)와 같은 순서다.
 * 네 칸은 같은 카드 틀이다: 맨 위 색 막대, 번호·이름, 제목, 설명, 아래 미니 화면(높이 고정).
 * 미니 화면은 우리 앱 화면을 HTML·SVG로 줄여 그린 그림이라 어느 화면에서도 선명하다. 뜻은 role="img"의 이름표가 전한다.
 * 움직임(2026-12-17 지시서): 카드는 화면에 들어올 때 뒤로 누운 자세에서 차례로 일어서고(80ms 간격), 마우스를 올리면 8px 떠오르며
 * 포인터 쪽으로 최대 7deg 기운다(Tilt card). 미니 화면은 들어올 때 한 번, 마우스를 올릴 때마다 다시 움직인다(Reveal):
 * 올리기 진행 막대가 차고, AI 편집은 9:16 테두리가 미끄러져 와 바깥을 어둡게 덮고 구간이 깔리며 재생 헤드가 지나가고,
 * 확인은 인물이 차례로 나타나 주인공에 체크가 튀어나오고, 받기는 겹쳐 있던 숏폼 셋이 부채처럼 펼쳐진다.
 */
const v = (vars: Record<string, string>) => vars as CSSProperties;
const STEPS: { title: string; desc: string; label: string; bar: string; mock: ReactNode; alt: string }[] = [
  {
    title: "긴 영상을 올려요",
    desc: "브이로그, 강의, 인터뷰처럼 30분 이하 영상이면 돼요. 올리는 동안 다른 일을 해도 괜찮아요.",
    label: "올리기",
    bar: "bg-clip-1",
    mock: <UploadMock />,
    alt: "영상을 끌어다 놓는 칸과 올라가는 중인 영상 파일",
  },
  {
    title: "AI가 볼 만한 구간을 골라요",
    desc: "이야기 흐름을 읽고 2~5개 구간을 고른 뒤, 주인공 둘레로 9:16 화면을 다시 잡아요. 다른 사람 얼굴은 흐리게 가려요.",
    label: "AI 편집",
    bar: "bg-clip-2",
    mock: <EditMock />,
    alt: "원본 화면에서 주인공 둘레로 9:16 테두리를 잡고 다른 얼굴은 흐리게 가린 모습, 아래 타임라인에 고른 구간 셋",
  },
  {
    title: "주인공과 자막을 확인해요",
    desc: "AI가 찾은 인물 중 주인공을 누르고, 잘못 들린 자막 단어만 고치면 돼요. 말소리가 없는 영상은 자막 단계를 건너뛰어요.",
    label: "확인",
    bar: "bg-clip-3",
    mock: <CheckMock />,
    alt: "찾은 인물 넷 가운데 주인공 하나를 고르고 자막 문장의 단어를 고치는 화면",
  },
  {
    title: "완성된 영상을 받아요",
    desc: "보통 5~15분이면 끝나요. 숏폼마다 미리 보고 바로 내려받을 수 있어요.",
    label: "받기",
    bar: "bg-clip-4",
    mock: <ResultMock />,
    alt: "완성된 숏폼 3개와 내려받기 단추",
  },
];

export function Steps() {
  return (
    <section aria-labelledby="steps-title" className="scene border-y border-line bg-paper">
      <div className="mx-auto flex w-full max-w-[1200px] flex-col gap-10 px-5 py-20 md:gap-12 md:px-10 md:py-28">
        <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between md:gap-10">
          <div className="flex flex-col gap-4">
            <Marker n="02" tc="00:00:08:00">
              만드는 순서
            </Marker>
            <h2 id="steps-title" className="m-0 text-title-page text-ink">
              올리고 기다리면 편집이 끝나요
            </h2>
          </div>
          <p className="m-0 max-w-[30em] leading-[1.7] text-fg-muted [text-wrap:pretty]">
            사람이 하는 일은 영상 올리기와 확인 두 번이에요. 구간 고르기, 세로 화면 다시 잡기, 자막 입히기 같은 편집은 CutPick이 다 해요.
          </p>
        </div>
        <ol className="m-0 grid list-none gap-4 p-0 md:grid-cols-2 md:gap-5 lg:grid-cols-4">
          {STEPS.map((s, i) => (
            <li key={s.title}>
              <Reveal className="h-full">
              <div className="rv-card h-full" style={v({ "--d": `${i * 80}ms` })}>
              <Tilt className="h-full rounded-2xl" bodyClassName="flex h-full flex-col overflow-hidden border border-line bg-surface shadow-[0_1px_2px_rgb(15_23_42/0.04),0_8px_24px_-16px_rgb(15_23_42/0.12)]">
              <span aria-hidden="true" className={`block h-1.5 ${s.bar}`} />
              <div className="flex flex-1 flex-col gap-5 p-5">
                <div className="flex flex-1 flex-col gap-2.5">
                  <span aria-hidden="true" className="flex items-center gap-2 text-[13px] font-semibold text-fg-muted">
                    <span className="font-mono tabular-nums text-fg">{String(i + 1).padStart(2, "0")}</span>
                    {s.label}
                  </span>
                  <h3 className="m-0 text-[19px] font-bold leading-[1.35] tracking-[-0.02em] text-ink">{s.title}</h3>
                  <p className="m-0 text-[15px] leading-[1.65] text-fg-muted [text-wrap:pretty]">{s.desc}</p>
                </div>
                <div role="img" aria-label={s.alt} className="h-52 overflow-hidden rounded-xl border border-line bg-paper select-none">
                  {s.mock}
                </div>
              </div>
              </Tilt>
              </div>
              </Reveal>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

/** 미니 화면 안 작은 아이콘(선 1.6). */
function Glyph({ d, className = "size-4" }: { d: string; className?: string }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 16 16" className={`flex-none ${className}`} fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
      <path d={d} />
    </svg>
  );
}
const UPLOAD = "M8 11V3M4.5 6.5 8 3l3.5 3.5M3 11.5V13h10v-1.5";
const FILM = "M3 2.5h10v11H3zM5.5 2.5v11M10.5 2.5v11M3 5.5h2.5M3 10.5h2.5M10.5 5.5H13M10.5 10.5H13";
const CHECK = "M3.5 8.5 6.5 11.5 12.5 4.5";
const DOWNLOAD = "M8 3v8M4.5 7.5 8 11l3.5-3.5M3 13h10";

/** 도형 사람(머리 + 어깨). */
function Person({ className, head = "bg-[#94a3b8]", body = "bg-[#64748b]" }: { className: string; head?: string; body?: string }) {
  return (
    <span className={`absolute ${className}`}>
      <span className={`absolute left-1/2 top-0 aspect-square w-[46%] -translate-x-1/2 rounded-full ${head}`} />
      <span className={`absolute inset-x-0 bottom-0 top-[52%] rounded-t-full ${body}`} />
    </span>
  );
}

/** 01 올리기: 끌어다 놓는 칸과 올라가는 파일 한 줄. */
function UploadMock() {
  return (
    <div className="flex h-full flex-col gap-2.5 p-3">
      <div className="flex flex-1 flex-col items-center justify-center gap-2 rounded-lg border-[1.5px] border-dashed border-line-strong/50 bg-surface">
        <span className="rv-bob grid size-9 place-items-center rounded-full bg-accent-soft text-accent-text" style={v({ "--d": "300ms" })}>
          <Glyph d={UPLOAD} />
        </span>
        <span className="rv-pop rounded-md bg-accent px-2.5 py-1 text-[11px] font-bold text-accent-ink" style={v({ "--d": "180ms" })}>
          영상 선택
        </span>
      </div>
      <div className="rv-rise flex flex-col gap-1.5 rounded-lg border border-line bg-surface px-2.5 py-2" style={v({ "--d": "260ms" })}>
        <div className="flex items-center gap-2 text-[11px]">
          <span className="text-fg-muted">
            <Glyph d={FILM} className="size-3.5" />
          </span>
          <span className="min-w-0 flex-1 truncate font-semibold text-fg">vlog.mp4</span>
          <span className="font-mono tabular-nums text-fg-muted">64%</span>
        </div>
        <span className="block h-1 overflow-hidden rounded-full bg-raised">
          <span className="rv-grow-x block h-full w-[64%] rounded-full bg-accent" style={v({ "--d": "420ms" })} />
        </span>
      </div>
    </div>
  );
}

/** 02 AI 편집: 16:9 원본에서 주인공 둘레 9:16 테두리, 다른 얼굴 흐림, 아래 타임라인에 고른 구간 셋. */
function EditMock() {
  return (
    <div className="deck flex h-full flex-col gap-2.5 p-3">
      <div className="relative flex-1 overflow-hidden rounded-md bg-media">
        <span className="absolute inset-x-0 bottom-0 h-[34%] bg-white/[0.04]" />
        <Person className="left-[12%] top-[30%] h-[70%] w-[18%]" head="bg-[#64748b] blur-[3px]" body="bg-[#475569]" />
        <Person className="left-[44%] top-[22%] h-[78%] w-[22%]" />
        <Person className="left-[76%] top-[34%] h-[66%] w-[16%]" head="bg-[#64748b] blur-[3px]" body="bg-[#475569]" />
        {/* 9:16 다시 잡기: 바깥은 어둡게 */}
        <span className="rv-grow-x absolute inset-y-0 left-0 w-[39%] bg-black/55" style={v({ "--d": "650ms" })} />
        <span className="rv-grow-x-r absolute inset-y-0 right-0 w-[29%] bg-black/55" style={v({ "--d": "650ms" })} />
        <span className="rv-slide absolute inset-y-0 left-[39%] w-[32%] rounded-[2px] border-2 border-accent" style={v({ "--d": "150ms", "--from": "-110%" })}>
          <span className="absolute left-1 top-1 rounded-[3px] bg-accent px-1 font-mono text-[9px] font-semibold leading-[1.5] text-accent-ink">9:16</span>
        </span>
      </div>
      <div className="relative h-6 rounded-[4px] bg-white/[0.05] bg-[repeating-linear-gradient(90deg,transparent_0_13px,rgb(255_255_255/0.05)_13px_14px)]">
        {[
          [8, 22],
          [40, 53],
          [70, 86],
        ].map(([a, b], j) => (
          <span
            key={a}
            className="rv-grow-x absolute inset-y-0 rounded-[3px] bg-accent"
            style={{ left: `${a}%`, width: `${b - a}%`, ...v({ "--d": `${600 + j * 140}ms` }) }}
          />
        ))}
        <span className="rv-sweep absolute -bottom-1 -top-1 left-0 right-0" style={v({ "--d": "500ms", "--from": "-78%" })}>
          <span className="absolute inset-y-0 left-[78%] w-0.5 -translate-x-1/2 bg-accent" />
        </span>
      </div>
    </div>
  );
}

/** 03 확인: 찾은 인물 넷 중 주인공 하나, 자막 한 줄에서 단어 하나를 고치는 중. */
function CheckMock() {
  return (
    <div className="flex h-full flex-col gap-2.5 p-3">
      <div className="grid grid-cols-4 gap-1.5 rounded-lg border border-line bg-surface p-2">
        {[0, 1, 2, 3].map((i) => (
          <span
            key={i}
            className={`rv-rise relative aspect-square overflow-hidden rounded-md bg-media ${i === 1 ? "ring-2 ring-accent ring-offset-1 ring-offset-surface" : ""}`}
            style={v({ "--d": `${100 + i * 70}ms` })}
          >
            <Person className="inset-x-[18%] bottom-0 top-[18%]" head={i === 1 ? "bg-[#cbd5e1]" : "bg-[#94a3b8]"} />
            {i === 1 && (
              <span className="rv-pop absolute right-0.5 top-0.5 grid size-3.5 place-items-center rounded-full bg-accent text-accent-ink" style={v({ "--d": "520ms" })}>
                <Glyph d={CHECK} className="size-2.5" />
              </span>
            )}
          </span>
        ))}
      </div>
      <div className="flex flex-1 flex-col justify-center gap-2 rounded-lg border border-line bg-surface px-2.5 py-2 text-[11px] leading-[1.4]">
        <div className="rv-rise flex items-baseline gap-2" style={v({ "--d": "380ms" })}>
          <span className="font-mono tabular-nums text-fg-muted">00:03</span>
          <span className="text-fg">여기가 제일 재밌어요</span>
        </div>
        <div className="rv-rise flex items-baseline gap-2" style={v({ "--d": "520ms" })}>
          <span className="font-mono tabular-nums text-fg-muted">00:07</span>
          <span className="text-fg">
            정상까지{" "}
            <span
              className="rv-pop inline-block rounded-[3px] bg-accent-soft px-0.5 font-semibold text-accent-text underline decoration-accent decoration-[1.5px] underline-offset-2"
              style={v({ "--d": "820ms" })}
            >
              올라가요
            </span>
          </span>
        </div>
      </div>
    </div>
  );
}

/** 04 받기: 실제 결과물 포스터 셋과 내려받기 단추. */
function ResultMock() {
  return (
    <div className="flex h-full flex-col gap-2.5 p-3">
      <div className="grid min-h-0 flex-1 grid-cols-3 gap-1.5">
        {HERO.slice(0, 3).map((c, i) => (
          <span
            key={c.name}
            className={`rv-fan relative min-h-0 overflow-hidden rounded-md bg-media ${i === 1 ? "z-[1]" : ""}`}
            // 가운데 겹친 자리(--fx, 기하 값)에서 펼쳐진다. 회전 --fr은 기준값이고 rvFan에서 --motion을 곱한다(1.5면 ±10.5deg).
            style={v({ "--d": "150ms", "--fx": ["104%", "0%", "-104%"][i], "--fr": ["-7deg", "0deg", "7deg"][i] })}
          >
            <img src={`/landing/${c.name}.jpg`} alt="" width={540} height={960} loading="lazy" className="absolute inset-0 size-full object-cover" />
            <span className="absolute left-1 top-1 rounded-[3px] bg-black/60 px-1 font-mono text-[9px] leading-[1.5] tabular-nums text-white">
              {String(i + 1).padStart(2, "0")}
            </span>
          </span>
        ))}
      </div>
      <div className="rv-rise flex items-center justify-between gap-2 rounded-lg border border-line bg-surface px-2.5 py-1.5" style={v({ "--d": "520ms" })}>
        <span className="text-[11px] font-semibold text-fg">숏폼 3개 준비됨</span>
        <span style={v({ "--d": "760ms" })} className="rv-pop inline-flex items-center gap-1 rounded-md bg-accent px-2 py-1 text-[10px] font-bold text-accent-ink">
          <Glyph d={DOWNLOAD} className="size-3" />
          내려받기
        </span>
      </div>
    </div>
  );
}
