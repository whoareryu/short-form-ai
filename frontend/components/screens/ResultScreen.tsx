"use client";

import { useCallback, useEffect, useState } from "react";
import { ConfirmDialog } from "@/components/result/ConfirmDialog";
import { ShortCard } from "@/components/result/ShortCard";
import type { ScreenProps } from "@/components/screens/types";
import { WorkScene } from "@/components/WorkScene";
import type { Project, Short } from "@/contracts/editing";
import { ApiError } from "@/lib/api";
import { editHookTitle, getShorts } from "@/lib/editing";
import { minutesKo } from "@/lib/format";
import { useMediaDuration } from "@/lib/useMediaDuration";

// 링크 공유는 두지 않는다: 프로젝트는 만든 계정에서만 열려 받은 사람은 404를 본다.
type Pending = { kind: "one"; short: Short } | { kind: "all" };

const CARD_STEP = 272 + 14; // 모바일 카드 폭 + 간격
const DOWNLOAD_GAP_MS = 600;
const HOOK_TITLE_MAX = 40;

function download(url: string) {
  // URL이 Content-Disposition: attachment를 싣고 있어 페이지를 떠나지 않고 내려받는다.
  const a = document.createElement("a");
  a.href = url;
  a.download = "";
  document.body.appendChild(a);
  a.click();
  a.remove();
}

/** 5. 결과(5a, 5c): 숏폼 카드와 다운로드. 영상 프로젝트는 다운로드 전에 항상 5b 확인 창을 거친다(사진 프로젝트는 바로 내려받는다). */
export function ResultScreen({ project, onChange }: ScreenProps) {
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

  const photo = project.kind === "photo";
  // 사진 프로젝트의 title은 처음 만든 훅 문구로 남고, 고친 문구는 hook_title(EDL)에만 바뀐다. 카드에는 지금 문구를 보인다.
  const list = (shorts ?? []).map((s) => (photo && s.hook_title ? { ...s, title: s.hook_title } : s));
  const elapsed = (Date.parse(project.updated_at) - Date.parse(project.created_at)) / 1000;

  const run = async (p: Pending) => {
    setPending(null);
    // 다운로드 주소는 서명 주소라 1시간 뒤 만료된다. 누를 때마다 목록을 새로 받아 그 주소로 내려받는다.
    let fresh: Short[];
    try {
      fresh = (await getShorts(project.id)).shorts;
    } catch {
      setLoadError(true);
      return;
    }
    setShorts(fresh);
    const ids = new Set((p.kind === "one" ? [p.short] : list).map((s) => s.short_id));
    const urls = fresh.filter((s) => ids.has(s.short_id)).flatMap((s) => (s.download_url ? [s.download_url] : []));
    for (let i = 0; i < urls.length; i++) {
      if (i > 0) await new Promise((r) => setTimeout(r, DOWNLOAD_GAP_MS));
      download(urls[i]);
    }
  };

  // 사진 프로젝트는 얼굴 흐림 단계가 없어 블러 확인 창 없이 바로 내려받는다.
  const ask = (p: Pending) => (photo ? void run(p) : setPending(p));

  const ready = shorts !== null && list.length > 0;
  const accentBtn = "flex items-center justify-center rounded-md bg-accent font-bold text-accent-ink transition-transform active:scale-[0.98] disabled:opacity-40";

  return (
    <WorkScene tone="blush" className="py-7 md:px-16 md:pb-20 md:pt-16">
      <div className="mx-auto flex w-full max-w-[1440px] flex-col gap-6 md:gap-12">
      <div className="flex flex-col gap-8 px-5 md:flex-row md:items-end md:justify-between md:px-0">
        <div className="flex flex-col gap-2 md:gap-3.5">
          <span className="flex items-center gap-2 text-[13px] font-semibold text-fg-muted">
            <span aria-hidden="true" className="size-1.5 rounded-full bg-coral-ink" />
            완료 · <span className="hidden md:inline">처리 </span>
            {minutesKo(elapsed)}
          </span>
          <h1 className="mega m-0 text-[clamp(36px,5vw,68px)] leading-[1.04] text-ink">
            {photo ? "홍보 영상이" : shorts === null ? "숏폼이" : `숏폼 ${list.length}개가`}
            <br className="md:hidden" /> <span className="text-coral-ink">준비됐어요</span>
          </h1>
          {!photo && <span className="hidden text-[15px] text-fg-muted md:inline">원본 {project.filename}</span>}
        </div>
        <div className="hidden gap-2.5 md:flex">
          <button type="button" disabled={!ready} onClick={() => ask({ kind: "all" })} className={`${accentBtn} h-12 px-6 text-[15px]`}>
            모두 다운로드
          </button>
        </div>
      </div>

      {project.rerender_failed_at && (
        <div className="px-5 md:px-0">
          <p role="status" className="m-0 max-w-[560px] rounded-md border border-danger bg-white/80 px-4 py-3.5 text-sm font-semibold">
            제목 바꾸기에 실패했어요. 다시 시도해 주세요.
          </p>
        </div>
      )}

      {loadError ? (
        <div className="px-5 md:px-0">
          <div role="alert" className="flex max-w-[560px] items-start gap-3 rounded-md border border-danger bg-white/80 px-4 py-3.5">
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
            className="glass flex snap-x snap-mandatory scroll-px-5 gap-3.5 overflow-x-auto border-x-0 px-5 py-5 [scrollbar-width:none] md:snap-none md:gap-6 md:rounded-[12px] md:border-x md:p-6 md:[scrollbar-width:auto]"
          >
            {shorts === null
              ? [0, 1, 2].map((i) => <div key={i} className="aspect-[9/16] w-[272px] flex-none rounded-md bg-blush md:w-[266px]" />)
              : list.map((s) => (
                  <div key={s.short_id} className="flex w-[272px] flex-none snap-start flex-col gap-3 md:w-[266px] md:gap-4">
                    <ShortCard short={s} sourceDuration={sourceDuration} promo={photo} onDownload={() => ask({ kind: "one", short: s })} />
                    {s.hook_title !== null && (
                      <HookTitle projectId={project.id} short={s} hookTitle={s.hook_title} onChange={onChange} />
                    )}
                  </div>
                ))}
          </div>

          {list.length > 1 && (
            <div aria-hidden="true" className="flex justify-center gap-1.5 md:hidden">
              {list.map((s, i) => (
                <span key={s.short_id} className={`h-1 ${i === slide ? "w-[18px] bg-coral-ink" : "w-1.5 bg-line-strong"}`} />
              ))}
            </div>
          )}

          <div className="flex flex-col gap-2.5 px-5 md:hidden">
            <button type="button" disabled={!ready} onClick={() => ask({ kind: "all" })} className={`${accentBtn} h-12 text-base`}>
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
      </div>
    </WorkScene>
  );
}

/** 숏폼 하나의 훅 제목을 고치고 그 숏폼만 다시 만든다. 보내면 프로젝트가 rendering이 되어 진행 화면으로 넘어간다. */
function HookTitle({
  projectId,
  short,
  hookTitle,
  onChange,
}: {
  projectId: string;
  short: Short;
  hookTitle: string;
  onChange: (project: Project) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(hookTitle);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const errorId = `hook-error-${short.short_id}`;

  const close = () => {
    setEditing(false);
    setValue(hookTitle);
    setError(null);
  };

  const submit = async () => {
    setSaving(true);
    setError(null);
    try {
      const next = await editHookTitle(projectId, short.short_id, { hook_title: value.trim() });
      if (next.status === "done") close(); // 같은 제목이라 다시 만들 것이 없다
      onChange(next);
    } catch (e) {
      if (e instanceof ApiError && e.status === 422) setError(`훅 제목은 1~${HOOK_TITLE_MAX}자로 적어 주세요.`);
      else if (e instanceof ApiError && e.status === 409) setError("지금은 고칠 수 없어요. 화면을 새로고침해 주세요.");
      else setError("저장하지 못했어요. 잠시 뒤 다시 시도해 주세요.");
    } finally {
      setSaving(false);
    }
  };

  if (!editing) {
    return (
      <div className="flex items-center justify-between gap-2.5 rounded-md border border-line bg-white/60 px-3.5 py-2.5">
        <div className="flex min-w-0 flex-col gap-0.5">
          <span className="text-xs text-fg-muted">훅 제목</span>
          <span className="truncate text-[14px] font-semibold">{hookTitle}</span>
        </div>
        <button
          type="button"
          onClick={() => setEditing(true)}
          aria-label={`${short.title} 훅 제목 고치기`}
          className="h-9 flex-none rounded-md border border-line-strong px-3 text-[13px] font-semibold hover:bg-raised"
        >
          고치기
        </button>
      </div>
    );
  }

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
      className="flex flex-col gap-2.5 rounded-md border border-line bg-white/60 px-3.5 py-3"
    >
      <label className="flex flex-col gap-1 text-xs text-fg-muted">
        훅 제목
        <input
          name="hook_title"
          type="text"
          autoComplete="off"
          autoFocus
          maxLength={HOOK_TITLE_MAX}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? errorId : undefined}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          className={`h-10 rounded-sm border bg-transparent px-3 text-[14px] text-fg ${error ? "border-danger" : "border-line-strong"}`}
        />
      </label>
      {error && (
        <span id={errorId} role="alert" className="text-xs text-danger">
          {error}
        </span>
      )}
      <div className="flex gap-2">
        <button
          type="submit"
          disabled={saving || value.trim() === ""}
          className="flex h-10 flex-1 items-center justify-center rounded-md bg-accent text-[14px] font-bold text-accent-ink transition-transform active:scale-[0.98] disabled:opacity-60"
        >
          {saving ? "보내는 중…" : "다시 만들기"}
        </button>
        <button
          type="button"
          onClick={close}
          disabled={saving}
          className="h-10 rounded-md border border-line-strong px-3.5 text-[14px] font-semibold hover:bg-raised"
        >
          취소
        </button>
      </div>
      <span className="text-xs text-fg-subtle">이 숏폼만 다시 만들어요</span>
    </form>
  );
}
