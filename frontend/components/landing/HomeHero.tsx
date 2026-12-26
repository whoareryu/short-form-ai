"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type CSSProperties, type DragEvent } from "react";
import { LoopVideo } from "@/components/landing/LoopVideo";
import { CLIPS } from "@/components/landing/media";
import { ARROW, Icon, PRIMARY, WRAP } from "@/components/landing/ui";
import { Caption } from "@/components/ui/Mark";
import { useMe } from "@/lib/auth";

/**
 * 히어로 둘레에 떠 있는 실제 결과물 조각 여덟 개(넓은 화면, 1024px 이상). 자리는 히어로 상자에 대한 %, w는 px 폭, r은 기울기,
 * z는 스크롤 깊이(클수록 더 빨리 떠오른다). 앞쪽 둘(video)만 보일 때 소리 없이 재생하고 나머지는 포스터 그림이다.
 */
type Frag = { src: string; video?: string; x: string; y: string; w: number; r: number; z: number; ratio: "9/16" | "3/4" };
const FRAGS: Frag[] = [
  { src: CLIPS.skiRun.name, video: CLIPS.skiRun.name, x: "left-[4%]", y: "top-[8%]", w: 168, r: -6, z: 70, ratio: "9/16" },
  { src: "photo-latte-2", x: "left-[15%]", y: "top-[46%]", w: 120, r: 5, z: 130, ratio: "3/4" },
  { src: CLIPS.surfBelong.name, x: "left-[2%]", y: "top-[62%]", w: 132, r: 3, z: 40, ratio: "9/16" },
  { src: CLIPS.xianDumpling.name, x: "left-[17%]", y: "top-[4%]", w: 104, r: 7, z: 160, ratio: "9/16" },
  { src: CLIPS.xianBurger.name, video: CLIPS.xianBurger.name, x: "right-[4%]", y: "top-[12%]", w: 172, r: 6, z: 60, ratio: "9/16" },
  { src: CLIPS.latte.name, x: "right-[16%]", y: "top-[3%]", w: 108, r: -7, z: 150, ratio: "9/16" },
  { src: CLIPS.skiMountain.name, x: "right-[15%]", y: "top-[55%]", w: 128, r: -4, z: 110, ratio: "9/16" },
  { src: "photo-latte-4", x: "right-[2%]", y: "top-[68%]", w: 116, r: 4, z: 50, ratio: "3/4" },
];
/** 좁은 화면(1024px 미만)에서 올리기 칸 아래 한 줄로 보이는 조각. 가운데 것이 가장 크다. */
const STRIP = [CLIPS.latte, CLIPS.skiRun, CLIPS.xianBurger, CLIPS.surfBelong, CLIPS.xianDumpling];

const UPLOAD_ICON = "M8 11V3M4.5 6.5 8 3l3.5 3.5M3 13h10";

/**
 * 첫 화면 히어로(2026-12-27 개편 PR-B): 화면 전체를 쓰는 night 바탕 위 큰 제목(제목체) 한 줄, 바로 아래 올리기 칸.
 * 올리기 칸은 모양만 끌어다 놓기이고, 누르거나 파일을 놓으면 올리기 화면(/video)으로 간다(로그인 전이면 로그인 → /video).
 * 실제 업로드는 /video 화면이 한다(파일은 넘기지 않는다: 놓은 뒤 거기서 다시 고른다고 칸 안에서 미리 알린다).
 * 스크롤하면 둘레 조각이 깊이만큼 살짝 떠오른다(--sy, 움직임 줄이기 설정이면 멈춘 그림, 화면 밖이면 계산을 멈춘다).
 */
export function HomeHero() {
  const me = useMe();
  const router = useRouter();
  const ref = useRef<HTMLElement>(null);
  const [drag, setDrag] = useState(false);
  const depth = useRef(0);
  const href = me === null ? "/login?next=%2Fvideo" : "/video";

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const reduce = matchMedia("(prefers-reduced-motion: reduce)");
    let raf = 0;
    let visible = true;
    const write = () => {
      raf = 0;
      const r = el.getBoundingClientRect();
      el.style.setProperty("--sy", Math.min(1, Math.max(0, -r.top / r.height)).toFixed(4));
    };
    const onScroll = () => {
      if (!visible || reduce.matches || raf) return;
      raf = requestAnimationFrame(write);
    };
    const io = new IntersectionObserver(([e]) => {
      visible = e.isIntersecting;
    });
    io.observe(el);
    addEventListener("scroll", onScroll, { passive: true });
    return () => {
      io.disconnect();
      removeEventListener("scroll", onScroll);
      cancelAnimationFrame(raf);
    };
  }, []);

  const hasFile = (e: DragEvent) => Array.from(e.dataTransfer.types).includes("Files");
  const onDrop = (e: DragEvent) => {
    if (!hasFile(e)) return;
    e.preventDefault();
    depth.current = 0;
    setDrag(false);
    router.push(href);
  };

  return (
    <section
      ref={ref}
      aria-labelledby="hero-title"
      className="relative isolate flex min-h-[calc(100svh-64px)] flex-col overflow-hidden bg-night lg:min-h-[max(680px,calc(100svh-64px))]"
    >
      {/* 둘레 조각(장식): 넓은 화면에서만 */}
      <div aria-hidden="true" className="pointer-events-none absolute inset-0 -z-10 hidden lg:block">
        {FRAGS.map((f, i) => (
          <div
            key={f.src}
            className={`hf-frag absolute ${f.x} ${f.y}`}
            style={{ width: f.w, "--r": `${f.r}deg`, "--z": f.z, "--d": `${120 + i * 60}ms` } as CSSProperties}
          >
            <div className="overflow-hidden rounded-2xl shadow-[0_24px_48px_-20px_rgb(0_0_0/0.9)] ring-1 ring-white/10">
              {f.video ? (
                <LoopVideo name={f.video} />
              ) : (
                <img
                  src={`/landing/${f.src}.jpg`}
                  alt=""
                  width={f.ratio === "9/16" ? 540 : 400}
                  height={f.ratio === "9/16" ? 960 : 533}
                  decoding="async"
                  className={`block w-full object-cover ${f.ratio === "9/16" ? "aspect-[9/16]" : "aspect-[3/4]"}`}
                />
              )}
            </div>
          </div>
        ))}
        {/* 가운데 글 뒤를 조금 어둡게 눌러 조각이 글과 겹쳐도 읽히게 한다 */}
        <span className="absolute inset-0 bg-[radial-gradient(38%_46%_at_50%_48%,rgb(11_12_14/0.92),transparent_100%)]" />
      </div>

      <div className={`${WRAP} hero-enter flex flex-1 flex-col items-center justify-center gap-8 py-14 text-center md:gap-10 md:py-20`}>
        <h1 id="hero-title" className="m-0 font-display text-display-hero text-ink">
          긴 영상,
          <br className="sm:hidden" /> 볼 만한 구간만
          <br />
          <Caption tilt>숏폼으로</Caption>
          <br className="sm:hidden" /> 잘라 드려요
        </h1>
        <p className="m-0 max-w-[30em] text-[16px] leading-[1.7] text-fg-muted [text-wrap:balance] md:text-[18px]">
          올리면 AI가 이야기 흐름을 보고 2~5편을 골라 세로로 다시 잡고, 자막까지 입혀요.
        </p>

        {/* 올리기 칸: 끌어다 놓기 모양 + [숏폼 만들기] */}
        <div
          onDragEnter={(e) => {
            if (!hasFile(e)) return;
            e.preventDefault();
            depth.current += 1;
            setDrag(true);
          }}
          onDragOver={(e) => hasFile(e) && e.preventDefault()}
          onDragLeave={() => {
            depth.current = Math.max(0, depth.current - 1);
            if (depth.current === 0) setDrag(false);
          }}
          onDrop={onDrop}
          className={`flex w-full max-w-[640px] flex-col items-center gap-4 rounded-3xl border-2 border-dashed px-5 py-6 transition-colors duration-150 sm:flex-row sm:gap-5 sm:py-5 sm:pl-6 sm:pr-5 sm:text-left ${drag ? "border-accent bg-accent/10" : "border-white/20 bg-white/[0.03]"}`}
        >
          <span aria-hidden="true" className="grid size-12 flex-none place-items-center rounded-full bg-accent text-accent-ink">
            <Icon d={UPLOAD_ICON} className="size-5" />
          </span>
          <span className="flex min-w-0 flex-1 flex-col gap-1">
            <strong className="text-[17px] font-bold tracking-[-0.02em] text-fg">
              {drag ? "놓으면 올리기 화면으로 가요" : "긴 영상 하나면 돼요"}
            </strong>
            <span className="text-[14px] text-fg-muted">
              {drag ? "거기서 이 영상을 한 번 더 골라 주세요" : "MP4, MOV, WEBM · 30분, 1080p 이하"}
            </span>
          </span>
          <Link href={href} className={`${PRIMARY} w-full flex-none sm:w-auto`}>
            숏폼 만들기
            <Icon d={ARROW} className="hot-nudge" />
          </Link>
        </div>
      </div>

      {/* 좁은 화면: 올리기 칸 아래 결과물 한 줄(장식) */}
      <div aria-hidden="true" className="flex items-end justify-center gap-3 pb-10 lg:hidden">
        {STRIP.map((c, i) => (
          <div
            key={c.name}
            className={`flex-none overflow-hidden rounded-xl ring-1 ring-white/10 ${i === 2 ? "w-[132px] md:w-[160px]" : "w-[96px] md:w-[124px]"} ${i % 2 ? "rotate-[3deg]" : "-rotate-[3deg]"}`}
          >
            <img src={`/landing/${c.name}.jpg`} alt="" width={540} height={960} decoding="async" className="block aspect-[9/16] w-full object-cover" />
          </div>
        ))}
      </div>
    </section>
  );
}
