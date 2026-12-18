"use client";

import { useEffect, useRef, useState } from "react";
import type { ScreenProps } from "@/components/screens/types";
import { STAGE_INFO, StageList } from "@/components/StageList";
import { TimelineTrack } from "@/components/Timeline";
import { VideoPromptNote } from "@/components/VideoPromptNote";
import { WorkScene } from "@/components/WorkScene";
import type { JobKind } from "@/contracts/editing";
import { activeStage, fromInputs, stagesOf } from "@/lib/flow";
import { clock2 } from "@/lib/format";

/** 단계별 제목(줄 단위). 숏폼 구성·렌더링 문구는 확정 전이다(README "문구는 확정 필요"). */
const TITLES: [string, string][] = [
  ["AI가 영상을", "분석하고 있어요"], // 전처리
  ["AI가 영상을", "분석하고 있어요"], // 분석
  ["숏폼을", "만들고 있어요"], // 숏폼 구성
  ["숏폼을", "만들고 있어요"], // 렌더링
];
const PHOTO_TITLES: [string, string][] = [
  ["사진으로 장면을", "구성하고 있어요"], // 구성
  ["홍보 영상을", "만들고 있어요"], // 만들기
];
const TRAVEL_TITLES: [string, string][] = [
  ["사진을 정리하고", "일기를 쓰고 있어요"], // 구성: 날짜순 정리·흐리기·장면 구성·글쓰기
  ["여행 영상을", "만들고 있어요"], // 만들기
];
const TRAVEL_VIDEO_TITLES: [string, string][] = [
  ["사진·영상을 정리하고", "일기를 쓰고 있어요"], // 구성: 찍은 순서 정리·흐리기·장면 고르기·글쓰기
  ["여행 영상을", "만들고 있어요"], // 만들기
];
const VLOG_TITLES: [string, string][] = [
  ["하루를 정리하고", "일기를 쓰고 있어요"], // 구성
  ["브이로그를", "만들고 있어요"], // 만들기
];

const SLOW_SECONDS = 20 * 60;

/** 2a/2b: uploaded·preprocessing·analyzing·planning·rendering. 상태 갱신(5초 폴링)은 ProjectView가 한다. */
export function ProcessingScreen({ project }: ScreenProps) {
  const photo = fromInputs(project);
  const titles =
    { travel: TRAVEL_TITLES, travel_video: TRAVEL_VIDEO_TITLES, vlog: VLOG_TITLES, photo: PHOTO_TITLES, video: TITLES }[project.kind];
  const stages = stagesOf(project);
  const stage = Math.max(0, activeStage(project));
  const [line1, line2] = titles[stage];

  // 경과 시간: 프로젝트 생성부터 지금까지, 1초마다 갱신
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  const seconds = (now - Date.parse(project.created_at)) / 1000;
  const elapsed = clock2(seconds);
  // 작업자가 멈추면 서버는 대기 작업을 실패로 바꾸지 않는다. 안내 시간(5~15분)을 넘기면 알려 준다.
  // 기준은 지금 단계에 들어온 시각(updated_at은 상태가 바뀔 때만 갱신된다): 오래전 프로젝트를 다시 만들 때 곧바로 뜨지 않게.
  const slow = (now - Date.parse(project.updated_at)) / 1000 > SLOW_SECONDS;

  // presigned URL은 폴링마다 새로 발급되므로 처음 받은 값을 유지해 영상이 다시 로드되지 않게 한다.
  const [src, setSrc] = useState(project.source_url);
  if (!src && project.source_url) setSrc(project.source_url);
  const [meta, setMeta] = useState<{ duration: number; height: number } | null>(null);

  return (
    <WorkScene
      className="grid grid-cols-1 items-start gap-7 px-5 pb-8 pt-7 md:gap-12 md:px-16 md:pb-20 md:pt-[72px] lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)] lg:gap-16"
    >
      {photo ? (
        <PromptPanel prompt={project.prompt ?? ""} label={project.kind === "photo" ? "홍보할 내용" : "남긴 메모"} />
      ) : (
        <div className="panel flex flex-col gap-4 rounded-2xl p-3 md:p-4">
          <div
            role="img"
            aria-label="업로드한 원본 영상 미리보기"
            className="relative aspect-video overflow-hidden rounded-xl bg-media"
          >
            {src ? (
              // 자동 재생하지 않는 정지 프레임. #t=0.1은 Safari에서 첫 프레임을 그리게 하는 미디어 프래그먼트다.
              <video
                src={`${src}#t=0.1`}
                muted
                playsInline
                preload="metadata"
                aria-hidden="true"
                tabIndex={-1}
                onLoadedMetadata={(e) => setMeta({ duration: e.currentTarget.duration, height: e.currentTarget.videoHeight })}
                className="absolute inset-0 size-full object-cover"
              />
            ) : (
              <span className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 font-mono text-xs text-white/60">
                원본 영상 프레임
              </span>
          )}
          {meta && Number.isFinite(meta.duration) && (
            <span className="absolute bottom-3 left-3 rounded-md bg-black/55 px-2 py-[5px] font-mono text-xs tabular-nums text-white md:bottom-5 md:left-5 md:px-2.5 md:py-1.5">
              {clock2(meta.duration)}
              {meta.height > 0 && <span className="hidden md:inline"> · {meta.height}p</span>}
            </span>
          )}
          {/* 시안은 탐지 개수를 보여 주지만 백엔드가 탐지 개수를 주지 않아 개수 없이 표시한다. 전처리·분석 단계에만 보인다. */}
          {stage <= 1 && (
            <span className="absolute right-5 top-5 hidden items-center gap-2 rounded-md bg-black/55 px-3 py-[7px] text-[13px] font-semibold text-white md:flex">
              <span aria-hidden="true" className="inline-block size-1.5 rounded-full bg-accent" />
              분석 중
            </span>
          )}
        </div>
        <span className="hidden px-1 text-sm text-fg-muted md:block">{project.filename}</span>
      </div>
      )}

      <div className="flex flex-col gap-7 md:gap-9">
        <div className="flex flex-col gap-2.5 md:gap-4">
          <span className="flex items-center gap-2 text-[13px] font-semibold text-fg-muted">
            <span aria-hidden="true" className="size-1.5 rounded-full bg-accent-text" />
            <span className="hidden md:inline">처리 중 · </span>경과 <span className="font-mono tabular-nums text-fg">{elapsed}</span>
          </span>
          <h1 className="m-0 text-title-work text-ink">
            {line1}
            <br />
            {line2}
          </h1>
        </div>
        {/* 숏폼 지시 문장. 숏폼 구성(plan)이 끝나 rendering에 오면 따랐는지 노트가 붙는다 */}
        <VideoPromptNote project={project} pending={project.status !== "rendering"} />
        {slow && (
          <p role="status" className="panel m-0 rounded-[10px] px-4 py-3 text-sm leading-[1.6]">
            평소보다 오래 걸리고 있어요. 처리 서버가 바쁘거나 멈췄을 수 있어요. 이 창을 닫았다가 나중에 다시 들어와도 이어서 볼 수 있어요.
          </p>
        )}
        <div className="panel flex flex-col gap-4 rounded-2xl px-5 pb-2 pt-5 md:px-6">
          <StageTrack stages={stages} current={stage} />
          <StageList stages={stages} current={stage} />
        </div>
        <CopyLinkBox text={photo ? "보통 몇 분이면 끝나요. 창을 닫아도 이 링크로 다시 들어오면 됩니다" : undefined} />
      </div>
    </WorkScene>
  );
}

/** 입력 프로젝트의 왼쪽 칸: 올린 설명·메모(prompt, 브이로그는 비어 있을 수 있다). 올린 사진·클립의 주소는 응답에 없어 보여 주지 않는다. */
function PromptPanel({ prompt, label }: { prompt: string; label: string }) {
  return (
    <div className="panel flex flex-col gap-2 rounded-2xl p-5 md:p-6">
      <span className="text-[13px] font-semibold text-fg-subtle">{label}</span>
      {prompt.trim() ? (
        <p className="m-0 whitespace-pre-wrap break-words text-base leading-[1.7]">{prompt}</p>
      ) : (
        <p className="m-0 text-base leading-[1.7] text-fg-muted">메모 없이 만들고 있어요</p>
      )}
    </div>
  );
}

/** 처리 단계를 트랙 하나의 구간들로. 재생 헤드는 지금 단계 가운데에 서 있고 단계가 바뀔 때만 옮겨진다. */
function StageTrack({ stages, current }: { stages: JobKind[]; current: number }) {
  return (
    <div aria-hidden="true" className="flex flex-col gap-2">
      <TimelineTrack
        duration={stages.length}
        playhead={current + 0.5}
        className="h-5"
        ranges={stages.map((_, i) => ({ start: i, end: i + 1, tone: i < current ? "pick" : i === current ? "active" : "plain" }))}
      />
      <div className={`grid text-[13px] ${stages.length === 2 ? "grid-cols-2" : "grid-cols-4"}`}>
        {stages.map((s, i) => (
          <span key={s} className={i === current ? "font-semibold text-fg" : "text-fg-subtle"}>
            {STAGE_INFO[s].name}
          </span>
        ))}
      </div>
    </div>
  );
}

function CopyLinkBox({ text = "약 5~15분 걸려요. 창을 닫아도 이 링크로 다시 들어오면 됩니다" }: { text?: string }) {
  const [href, setHref] = useState("");
  const [copied, setCopied] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => {
    setHref(window.location.href);
    return () => clearTimeout(timer.current);
  }, []);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(window.location.href);
    } catch {
      return; // 복사 권한이 없으면 표시된 링크를 직접 복사할 수 있다(데스크톱)
    }
    setCopied(true);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className="panel flex flex-col gap-3 rounded-2xl p-4 md:gap-3.5 md:p-5">
      <span className="text-sm leading-[1.55] md:text-[15px]">{text}</span>
      <div className="flex gap-2">
        <span className="hidden h-11 min-w-0 flex-1 items-center overflow-hidden whitespace-nowrap rounded-[10px] border border-line bg-surface px-3.5 font-mono text-[13px] text-fg-muted md:flex">
          {href.replace(/^https?:\/\//, "")}
        </span>
        <button
          type="button"
          aria-live="polite"
          onClick={copy}
          className="flex h-12 flex-1 items-center justify-center whitespace-nowrap rounded-[10px] bg-accent px-[18px] text-[15px] font-bold text-accent-ink md:h-11 md:flex-none md:text-sm"
        >
          {copied ? "복사됨 ✓" : "링크 복사"}
        </button>
      </div>
    </div>
  );
}
