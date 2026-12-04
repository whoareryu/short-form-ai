"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ConfirmDialog } from "@/components/result/ConfirmDialog";
import { ShortCard } from "@/components/result/ShortCard";
import type { ScreenProps } from "@/components/screens/types";
import type { Short } from "@/contracts/editing";
import { getShorts } from "@/lib/editing";
import { minutesKo } from "@/lib/format";

type Pending = { kind: "one"; short: Short } | { kind: "all" } | { kind: "share" };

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

/** 5. 결과(5a, 5c): 숏폼 카드와 다운로드·공유. 다운로드·공유 전에는 항상 5b 확인 창을 거친다. */
export function ResultScreen({ project }: ScreenProps) {
  const [shorts, setShorts] = useState<Short[] | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [pending, setPending] = useState<Pending | null>(null);
  const [copied, setCopied] = useState(false);
  const [slide, setSlide] = useState(0);
  const copyTimer = useRef<ReturnType<typeof setTimeout>>(undefined);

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
    return () => clearTimeout(copyTimer.current);
  }, [load]);

  const list = shorts ?? [];
  const elapsed = (Date.parse(project.updated_at) - Date.parse(project.created_at)) / 1000;

  const run = async (p: Pending) => {
    setPending(null);
    if (p.kind === "share") {
      try {
        await navigator.clipboard.writeText(window.location.href);
        setCopied(true);
        clearTimeout(copyTimer.current);
        copyTimer.current = setTimeout(() => setCopied(false), 2000);
      } catch {}
      return;
    }
    const urls = (p.kind === "one" ? [p.short] : list).flatMap((s) => (s.download_url ? [s.download_url] : []));
    for (let i = 0; i < urls.length; i++) {
      if (i > 0) await new Promise((r) => setTimeout(r, DOWNLOAD_GAP_MS));
      download(urls[i]);
    }
  };

  const shareLabel = copied ? "복사됨 ✓" : "링크 공유";
  const ready = shorts !== null && list.length > 0;
  const outlineBtn = "flex items-center justify-center rounded-2xl border border-line-strong bg-surface font-semibold hover:bg-raised disabled:opacity-40";
  const accentBtn = "flex items-center justify-center rounded-2xl bg-accent font-bold text-accent-ink disabled:opacity-40";

  return (
    <main id="main" className="mx-auto flex w-full max-w-[1440px] flex-col gap-6 py-7 md:gap-12 md:px-16 md:pb-20 md:pt-16">
      <div className="flex flex-col gap-8 px-5 md:flex-row md:items-end md:justify-between md:px-0">
        <div className="flex flex-col gap-2 md:gap-3.5">
          <span className="w-fit rounded-full bg-accent-soft px-3 py-1.5 text-[13px] font-bold text-accent">
            완료 · <span className="hidden md:inline">처리 </span>
            {minutesKo(elapsed)}
          </span>
          <h1 className="m-0 font-head text-[32px] leading-[1.12] tracking-[-0.04em] md:text-[56px] md:leading-[1.05] md:tracking-[-0.045em]">
            {shorts === null ? "숏폼이" : `숏폼 ${list.length}개가`}
            <br className="md:hidden" /> 준비됐어요
          </h1>
          <span className="hidden text-[15px] text-fg-muted md:inline">원본 {project.filename}</span>
        </div>
        <div className="hidden gap-2.5 md:flex">
          <button type="button" disabled={!ready} onClick={() => setPending({ kind: "share" })} className={`${outlineBtn} h-[50px] px-[22px] text-[15px]`}>
            {shareLabel}
          </button>
          <button type="button" disabled={!ready} onClick={() => setPending({ kind: "all" })} className={`${accentBtn} h-[50px] px-6 text-[15px]`}>
            모두 다운로드
          </button>
        </div>
      </div>
      <span role="status" className="sr-only">
        {copied ? "링크를 복사했어요" : ""}
      </span>

      {loadError ? (
        <div className="px-5 md:px-0">
          <div role="alert" className="flex max-w-[560px] items-start gap-3 rounded-xl border border-danger/35 bg-danger-soft px-4 py-3.5">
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
          <div
            aria-busy={shorts === null}
            onScroll={(e) => setSlide(Math.round(e.currentTarget.scrollLeft / CARD_STEP))}
            className="flex snap-x snap-mandatory scroll-px-5 gap-3.5 overflow-x-auto px-5 [scrollbar-width:none] md:snap-none md:gap-6 md:px-0 md:[scrollbar-width:auto]"
          >
            {shorts === null
              ? [0, 1, 2].map((i) => <div key={i} className="aspect-[9/16] w-[272px] flex-none rounded-card bg-raised md:w-[266px]" />)
              : list.map((s) => <ShortCard key={s.short_id} short={s} onDownload={() => setPending({ kind: "one", short: s })} />)}
          </div>

          {list.length > 1 && (
            <div aria-hidden="true" className="flex justify-center gap-1.5 md:hidden">
              {list.map((s, i) => (
                <span key={s.short_id} className={`h-1.5 rounded-full ${i === slide ? "w-[18px] bg-accent" : "w-1.5 bg-line-strong"}`} />
              ))}
            </div>
          )}

          <div className="flex flex-col gap-2.5 px-5 md:hidden">
            <button type="button" disabled={!ready} onClick={() => setPending({ kind: "all" })} className={`${accentBtn} h-[52px] text-base`}>
              모두 다운로드
            </button>
            <button type="button" disabled={!ready} onClick={() => setPending({ kind: "share" })} className={`${outlineBtn} h-[52px] text-base`}>
              {shareLabel}
            </button>
          </div>
        </>
      )}

      {pending && (
        <ConfirmDialog
          shorts={list}
          confirmLabel={pending.kind === "share" ? "확인하고 링크 복사" : "확인하고 다운로드"}
          onCancel={() => setPending(null)}
          onConfirm={() => run(pending)}
        />
      )}
    </main>
  );
}
