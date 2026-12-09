"use client";

import { useCallback, useEffect, useState } from "react";
import { ConfirmDialog } from "@/components/result/ConfirmDialog";
import { ShortCard } from "@/components/result/ShortCard";
import type { ScreenProps } from "@/components/screens/types";
import type { Short } from "@/contracts/editing";
import { getShorts } from "@/lib/editing";
import { minutesKo } from "@/lib/format";
import { useMediaDuration } from "@/lib/useMediaDuration";

// 링크 공유는 두지 않는다: 프로젝트는 만든 계정에서만 열려 받은 사람은 404를 본다.
type Pending = { kind: "one"; short: Short } | { kind: "all" };

const CARD_STEP = 272 + 14; // 모바일 카드 폭 + 간격
const DOWNLOAD_GAP_MS = 600;

function download(url: string) {
  // URL이 Content-Disposition: attachment를 싣고 있어 페이지를 떠나지 않고 내려받는다.
  const a = document.createElement("a");
  a.href = url;
  a.download = "";
  document.body.appendChild(a);
  a.click();
  a.remove();
}

/** 5. 결과(5a, 5c): 숏폼 카드와 다운로드. 다운로드 전에는 항상 5b 확인 창을 거친다. */
export function ResultScreen({ project }: ScreenProps) {
  const [shorts, setShorts] = useState<Short[] | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [pending, setPending] = useState<Pending | null>(null);
  const [slide, setSlide] = useState(0);
  // 원본 길이는 응답에 없어 원본 주소의 메타데이터에서 읽는다. 못 읽으면 카드의 구간 막대만 숨긴다.
  const sourceDuration = useMediaDuration(project.source_url);

  const load = useCallback(async () => {
    setLoadError(false);
    try {
      setShorts((await getShorts(project.id)).shorts);
    } catch {
      setLoadError(true);
    }
  }, [project.id]);

  useEffect(() => {
    load();
  }, [load]);

  const list = shorts ?? [];
  const elapsed = (Date.parse(project.updated_at) - Date.parse(project.created_at)) / 1000;

  const run = async (p: Pending) => {
    setPending(null);
    const urls = (p.kind === "one" ? [p.short] : list).flatMap((s) => (s.download_url ? [s.download_url] : []));
    for (let i = 0; i < urls.length; i++) {
      if (i > 0) await new Promise((r) => setTimeout(r, DOWNLOAD_GAP_MS));
      download(urls[i]);
    }
  };

  const ready = shorts !== null && list.length > 0;
  const accentBtn = "flex items-center justify-center rounded-md bg-accent font-bold text-accent-ink transition-transform active:scale-[0.98] disabled:opacity-40";

  return (
    <main id="main" className="mx-auto flex w-full max-w-[1440px] flex-col gap-6 py-7 md:gap-12 md:px-16 md:pb-20 md:pt-16">
      <div className="flex flex-col gap-8 px-5 md:flex-row md:items-end md:justify-between md:px-0">
        <div className="flex flex-col gap-2 md:gap-3.5">
          <span className="flex items-center gap-2 text-[13px] font-semibold text-fg-muted">
            <span aria-hidden="true" className="size-1.5 rounded-full bg-accent-text" />
            완료 · <span className="hidden md:inline">처리 </span>
            {minutesKo(elapsed)}
          </span>
          <h1 className="m-0 font-head text-[32px] leading-[1.12] tracking-[-0.04em] md:text-[48px] md:leading-[1.08] md:tracking-[-0.04em]">
            {shorts === null ? "숏폼이" : `숏폼 ${list.length}개가`}
            <br className="md:hidden" /> 준비됐어요
          </h1>
          <span className="hidden text-[15px] text-fg-muted md:inline">원본 {project.filename}</span>
        </div>
        <div className="hidden gap-2.5 md:flex">
          <button type="button" disabled={!ready} onClick={() => setPending({ kind: "all" })} className={`${accentBtn} h-12 px-6 text-[15px]`}>
            모두 다운로드
          </button>
        </div>
      </div>

      {loadError ? (
        <div className="px-5 md:px-0">
          <div role="alert" className="flex max-w-[560px] items-start gap-3 rounded-sm border border-danger bg-danger-soft px-4 py-3.5">
            <span aria-hidden="true" className="font-bold text-danger">!</span>
            <div className="flex flex-1 flex-col gap-1">
              <span className="text-sm font-semibold">숏폼 목록을 불러오지 못했어요</span>
              <span className="text-[13px] text-fg-muted">네트워크 연결을 확인한 뒤 다시 시도해 주세요.</span>
            </div>
            <button type="button" onClick={load} className="text-[13px] font-semibold underline underline-offset-[3px]">
              다시 시도
            </button>
          </div>
        </div>
      ) : (
        <>
          {/* 출력 빈(bin): 만든 숏폼을 나란히 둔 패널 */}
          <div
            aria-busy={shorts === null}
            onScroll={(e) => setSlide(Math.round(e.currentTarget.scrollLeft / CARD_STEP))}
            className="flex snap-x snap-mandatory scroll-px-5 gap-3.5 overflow-x-auto border-y border-line bg-surface px-5 py-5 [scrollbar-width:none] md:snap-none md:gap-6 md:rounded-sm md:border md:p-6 md:[scrollbar-width:auto]"
          >
            {shorts === null
              ? [0, 1, 2].map((i) => <div key={i} className="aspect-[9/16] w-[272px] flex-none rounded-sm bg-raised md:w-[266px]" />)
              : list.map((s) => <ShortCard key={s.short_id} short={s} sourceDuration={sourceDuration} onDownload={() => setPending({ kind: "one", short: s })} />)}
          </div>

          {list.length > 1 && (
            <div aria-hidden="true" className="flex justify-center gap-1.5 md:hidden">
              {list.map((s, i) => (
                <span key={s.short_id} className={`h-1 ${i === slide ? "w-[18px] bg-accent-text" : "w-1.5 bg-line-strong"}`} />
              ))}
            </div>
          )}

          <div className="flex flex-col gap-2.5 px-5 md:hidden">
            <button type="button" disabled={!ready} onClick={() => setPending({ kind: "all" })} className={`${accentBtn} h-12 text-base`}>
              모두 다운로드
            </button>
          </div>
        </>
      )}

      {pending && (
        <ConfirmDialog
          shorts={list}
          blurEnabled={project.blur_enabled}
          confirmLabel="확인하고 다운로드"
          onCancel={() => setPending(null)}
          onConfirm={() => run(pending)}
        />
      )}
    </main>
  );
}
