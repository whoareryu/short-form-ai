"use client";

import { useEffect, useRef, useState, type DragEvent, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { AppHeader } from "@/components/AppHeader";
import { ACCEPT, contentTypeOf, hintOf, issuesOf, readMeta, type Issue, type VideoMeta } from "@/components/upload/check";
import { ApiError } from "@/lib/api";
import { completeUpload, createProject, uploadToStorage } from "@/lib/editing";
import { bytes, clock2 } from "@/lib/format";

type Picked = { file: File; type: string; url: string; meta: VideoMeta };
type View =
  | { k: "idle" }
  | { k: "checking" }
  | { k: "uploading"; p: Picked }
  | { k: "failed"; p: Picked }
  | { k: "invalid"; name: string; issues: Issue[]; hint: string };
type Progress = { loaded: number; total: number; start: number };

const STRIPES = "repeating-linear-gradient(135deg,rgba(255,255,255,0.025) 0 1px,transparent 1px 12px),#161514";
const THUMB = "repeating-linear-gradient(135deg,rgba(255,255,255,0.05) 0 1px,transparent 1px 9px),#282623";
const PRIMARY = "flex h-[52px] items-center justify-center bg-accent px-7 text-base font-bold text-accent-ink";

function eta(p: Progress): string {
  const pct = p.total ? Math.floor((p.loaded / p.total) * 100) : 0;
  const elapsed = (performance.now() - p.start) / 1000;
  if (p.loaded <= 0 || elapsed < 1 || pct >= 100) return `${pct}%`;
  const left = (p.total - p.loaded) / (p.loaded / elapsed);
  return `${pct}% · 약 ${left < 60 ? `${Math.max(1, Math.ceil(left))}초` : `${Math.ceil(left / 60)}분`} 남음`;
}

export function UploadScreen() {
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const ctrl = useRef<AbortController | null>(null);
  const urlRef = useRef<string | null>(null);
  const depth = useRef(0);
  const [view, setView] = useState<View>({ k: "idle" });
  const [drag, setDrag] = useState<{ name?: string } | null>(null);
  const [progress, setProgress] = useState<Progress>({ loaded: 0, total: 0, start: 0 });

  const dropUrl = () => {
    if (urlRef.current) URL.revokeObjectURL(urlRef.current);
    urlRef.current = null;
  };
  useEffect(
    () => () => {
      ctrl.current?.abort();
      dropUrl();
    },
    [],
  );

  const pick = () => input.current?.click();

  async function upload(p: Picked) {
    const c = new AbortController();
    ctrl.current = c;
    setProgress({ loaded: 0, total: p.file.size, start: performance.now() });
    setView({ k: "uploading", p });
    try {
      const created = await createProject({ filename: p.file.name, content_type: p.type, size_bytes: p.file.size });
      if (c.signal.aborted) return;
      const start = performance.now();
      await uploadToStorage(
        created.upload_url,
        created.upload_headers,
        p.file,
        (loaded, total) => setProgress({ loaded, total, start }),
        c.signal,
      );
      if (c.signal.aborted) return;
      await completeUpload(created.project.id);
      if (c.signal.aborted) return;
      router.push(`/projects/${created.project.id}`);
    } catch (e) {
      if (c.signal.aborted) return;
      if (e instanceof ApiError && e.status === 422) {
        setView({
          k: "invalid",
          name: p.file.name,
          issues: [{ label: `파일 ${bytes(p.file.size)}`, reason: "크기나 이름이 올릴 수 있는 범위를 넘었어요" }],
          hint: "파일 이름을 짧게 바꾸거나 더 작은 크기로 내보낸 뒤 다시 올려 주세요.",
        });
        dropUrl();
      } else {
        setView({ k: "failed", p });
      }
    }
  }

  async function accept(file: File) {
    dropUrl();
    const type = contentTypeOf(file);
    if (!type) {
      const ext = file.name.includes(".") ? file.name.split(".").pop()!.toUpperCase() : file.type || "알 수 없음";
      const issues = [{ label: `형식 ${ext}`, reason: "MP4 · MOV · WEBM만 올릴 수 있어요" }];
      setView({ k: "invalid", name: file.name, issues, hint: hintOf(issues) });
      return;
    }
    const url = URL.createObjectURL(file);
    urlRef.current = url;
    setView({ k: "checking" });
    let meta: VideoMeta;
    try {
      meta = await readMeta(url);
    } catch {
      const issues = [{ label: "영상 정보", reason: "길이와 해상도를 읽지 못했어요" }];
      setView({ k: "invalid", name: file.name, issues, hint: hintOf(issues) });
      dropUrl();
      return;
    }
    if (urlRef.current !== url) return; // 확인하는 사이 다른 파일을 골랐다
    const issues = issuesOf(meta);
    if (issues.length) {
      setView({ k: "invalid", name: file.name, issues, hint: hintOf(issues) });
      dropUrl();
      return;
    }
    void upload({ file, type, url, meta });
  }

  function cancel() {
    ctrl.current?.abort();
    dropUrl();
    setView({ k: "idle" });
  }

  const busy = view.k === "uploading" || view.k === "checking";
  const onDragEnter = (e: DragEvent) => {
    if (busy || !e.dataTransfer.types.includes("Files")) return;
    e.preventDefault();
    depth.current += 1;
    setDrag({ name: e.dataTransfer.files[0]?.name });
  };
  const onDragOver = (e: DragEvent) => {
    e.preventDefault();
    e.dataTransfer.dropEffect = busy ? "none" : "copy";
  };
  const onDragLeave = () => {
    depth.current = Math.max(0, depth.current - 1);
    if (depth.current === 0) setDrag(null);
  };
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    depth.current = 0;
    setDrag(null);
    const file = e.dataTransfer.files[0];
    if (!busy && file) void accept(file);
  };

  let panel: ReactNode;
  if (drag) panel = <DragOver name={drag.name} />;
  else if (view.k === "uploading" || view.k === "failed") {
    const pct = progress.total ? Math.floor((progress.loaded / progress.total) * 100) : 0;
    panel = (
      <Uploading p={view.p} pct={pct} text={eta(progress)} failed={view.k === "failed"} onCancel={cancel} onRetry={() => void upload(view.p)} />
    );
  } else if (view.k === "invalid") panel = <Invalid {...view} onPick={pick} />;
  else panel = <Idle onPick={pick} disabled={view.k === "checking"} />;

  return (
    <>
      <AppHeader stepper={{ step: 0, skipped: false, failedAt: -1 }} />
      <main
        id="main"
        className="flex flex-col gap-7 px-5 pb-8 pt-9 md:gap-16 md:px-16 md:pb-[88px] md:pt-20 lg:grid lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:items-stretch"
      >
        <div className="contents md:flex md:flex-col md:gap-10">
          <div className="order-1 flex flex-col gap-4 md:order-none md:gap-6">
            <span className="font-mono text-[11px] tracking-[0.14em] text-accent md:text-[12px]">LONG → SHORT · 9:16</span>
            <h1 className="m-0 font-head text-[40px] font-normal leading-[1.08] tracking-[-0.045em] md:text-[72px] md:leading-[1.04]">
              긴 영상 하나로
              <br />
              숏폼 다섯 개까지
            </h1>
            <p className="m-0 text-[15px] leading-[1.6] text-fg-muted md:hidden">
              AI가 주인공 외 얼굴과 번호판을 가리고, 9:16 숏폼 2~5개로 잘라 자막까지 입혀 드려요.
            </p>
            <p className="m-0 hidden text-[17px] leading-[1.65] text-fg-muted [text-wrap:pretty] md:block">
              영상을 올리면 AI가 주인공을 찾아 다른 얼굴과 번호판을 가리고, 이야기 흐름에 맞춰 9:16 숏폼 2~5개로 잘라
              자막·스티커·필터까지 입혀 드려요.
            </p>
          </div>

          <dl className="m-0 hidden flex-col border-t border-white/8 md:flex">
            {[
              ["길이", "10분 이하"],
              ["해상도", "1080p 이하"],
              ["처리 시간", "약 5~15분"],
            ].map(([k, v]) => (
              <div key={k} className="flex justify-between border-b border-white/8 py-3.5 text-[15px]">
                <dt className="font-mono text-[12px] text-fg-subtle">{k}</dt>
                <dd className="m-0">{v}</dd>
              </div>
            ))}
          </dl>
          <ul className="order-3 m-0 flex list-none flex-wrap gap-2 p-0 md:hidden">
            {["10분 이하", "1080p 이하", "약 5~15분 처리"].map((t) => (
              <li key={t} className="border border-line px-3 py-2 text-[13px] text-fg-muted">
                {t}
              </li>
            ))}
          </ul>

          <div className="order-4 flex gap-3 bg-surface p-4 md:order-none md:gap-3.5 md:border md:border-white/6 md:p-5">
            <span aria-hidden="true" className="mt-1.5 size-2 flex-none bg-accent md:mt-[7px]" />
            <div className="flex flex-col gap-1">
              <strong className="text-[14px] font-normal leading-[1.55] md:text-[15px] md:font-semibold md:leading-normal">
                주인공이 아닌 얼굴은 기본으로 블러됩니다
              </strong>
              <span className="hidden text-[14px] leading-[1.55] text-fg-muted md:block">
                다음 단계에서 주인공을 고르면 나머지 얼굴과 번호판이 자동으로 가려져요.
              </span>
            </div>
          </div>
        </div>

        <div
          className="order-2 flex min-h-[260px] flex-col md:order-none md:min-h-[540px]"
          onDragEnter={onDragEnter}
          onDragOver={onDragOver}
          onDragLeave={onDragLeave}
          onDrop={onDrop}
        >
          <input
            ref={input}
            type="file"
            accept={ACCEPT}
            hidden
            tabIndex={-1}
            aria-hidden="true"
            onChange={(e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              if (f) void accept(f);
            }}
          />
          {panel}
        </div>
      </main>
    </>
  );
}

function Idle({ onPick, disabled }: { onPick: () => void; disabled: boolean }) {
  return (
    <div
      className="flex flex-1 flex-col items-center justify-center gap-4 border-[1.5px] border-dashed border-white/42 px-5 md:gap-[22px]"
      style={{ background: STRIPES }}
    >
      <span
        aria-hidden="true"
        className="grid size-14 place-items-center bg-raised text-[22px] md:size-[72px] md:border md:border-white/10 md:text-[26px]"
      >
        ↑
      </span>
      <div className="hidden flex-col items-center gap-2 text-center md:flex">
        <strong className="text-[26px] font-bold tracking-[-0.02em]">영상을 여기에 끌어다 놓으세요</strong>
        <span className="text-[15px] text-fg-muted">MP4 · MOV · WEBM, 파일 하나만 올릴 수 있어요</span>
      </div>
      <button type="button" className={PRIMARY} onClick={onPick} disabled={disabled} aria-busy={disabled || undefined}>
        <span className="md:hidden">영상 선택</span>
        <span className="hidden md:inline">파일 선택</span>
      </button>
      <span className="text-[13px] text-fg-muted md:hidden">갤러리나 파일에서 골라 주세요</span>
      <span className="hidden font-mono text-[11px] tracking-[0.04em] text-fg-subtle md:inline" aria-live="polite">
        {disabled ? "길이와 해상도를 확인하고 있어요" : "올리기 전에 길이와 해상도를 먼저 확인해요"}
      </span>
    </div>
  );
}

function DragOver({ name }: { name?: string }) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-4 border-[1.5px] border-solid border-accent bg-accent-soft px-5 text-center">
      <span aria-hidden="true" className="grid size-[72px] place-items-center bg-accent text-[26px] font-bold text-accent-ink">
        ↓
      </span>
      <strong className="text-[24px] font-bold tracking-[-0.02em]">놓으면 바로 확인을 시작해요</strong>
      {name && <span className="text-[14px] text-fg-muted">{name}</span>}
    </div>
  );
}

function Uploading(props: {
  p: Picked;
  pct: number;
  text: string;
  failed: boolean;
  onCancel: () => void;
  onRetry: () => void;
}) {
  const { p, pct, text, failed, onCancel, onRetry } = props;
  return (
    <div className="flex flex-1 flex-col gap-6 border border-white/8 bg-surface p-5 md:p-7">
      <div className="flex items-center gap-[18px]">
        <div className="relative aspect-video w-32 flex-none overflow-hidden" style={{ background: THUMB }}>
          <video
            src={`${p.url}#t=0.1`}
            muted
            playsInline
            preload="metadata"
            aria-hidden="true"
            tabIndex={-1}
            className="absolute inset-0 size-full object-cover"
          />
        </div>
        <div className="flex min-w-0 flex-col gap-1.5">
          <strong className="truncate text-[17px] font-semibold">{p.file.name}</strong>
          <span className="font-mono text-[12px] text-fg-muted">
            {clock2(p.meta.duration)} · {p.meta.width}×{p.meta.height} · {bytes(p.file.size)}
          </span>
        </div>
      </div>
      <ul className="m-0 flex list-none flex-wrap gap-2 p-0">
        {["길이 10분 이하", "해상도 1080p"].map((t) => (
          <li key={t} className="bg-accent-soft px-3 py-[7px] text-[13px] font-semibold text-accent">
            <span aria-hidden="true">✓ </span>
            {t}
          </li>
        ))}
      </ul>
      <div className="flex-1" />
      {failed ? (
        <div role="alert" className="flex flex-col gap-3">
          <span className="text-[15px] font-semibold text-danger">
            <span aria-hidden="true">✕ </span>업로드를 시작하지 못했어요. 잠시 뒤 다시 시도해 주세요.
          </span>
          <button type="button" className={PRIMARY} onClick={onRetry}>
            다시 시도
          </button>
        </div>
      ) : (
        <div className="flex flex-col gap-2.5">
          <div className="flex items-baseline justify-between gap-3">
            <span className="text-[15px] font-semibold">업로드 중</span>
            <span className="font-mono text-[13px] text-fg-muted" aria-live="polite">
              {text}
            </span>
          </div>
          <div
            role="progressbar"
            aria-label="업로드 진행률"
            aria-valuenow={pct}
            aria-valuemin={0}
            aria-valuemax={100}
            className="h-1.5 overflow-hidden bg-white/20"
          >
            <div className="h-full bg-accent" style={{ width: `${pct}%` }} />
          </div>
        </div>
      )}
      <div className="flex items-center justify-between gap-3">
        <span className="text-[13px] text-fg-subtle">업로드가 끝나면 자동으로 분석을 시작해요</span>
        <button
          type="button"
          onClick={onCancel}
          className="-my-3 inline-flex min-h-11 flex-none items-center text-[14px] text-fg-muted underline underline-offset-[3px]"
        >
          취소
        </button>
      </div>
    </div>
  );
}

function Invalid({ name, issues, hint, onPick }: { name: string; issues: Issue[]; hint: string; onPick: () => void }) {
  return (
    <div
      role="alert"
      className="flex flex-1 flex-col gap-[22px] border-[1.5px] border-[rgba(255,107,94,0.8)] bg-[rgba(255,107,94,0.06)] p-5 md:p-7"
    >
      <div className="flex flex-col gap-1.5">
        <strong className="text-[22px] font-bold tracking-[-0.02em]">이 영상은 올릴 수 없어요</strong>
        <span className="break-all text-[14px] text-fg-muted">{name}</span>
      </div>
      <ul className="m-0 flex list-none flex-col border-t border-white/8 p-0">
        {issues.map((i) => (
          <li key={i.label} className="flex flex-wrap justify-between gap-x-3 border-b border-white/8 py-3 text-[14px]">
            <span className="font-semibold text-danger">
              <span aria-hidden="true">✕ </span>
              {i.label}
            </span>
            <span className="text-fg-muted">{i.reason}</span>
          </li>
        ))}
      </ul>
      <span className="text-[14px] leading-[1.55] text-fg-muted">{hint}</span>
      <div className="flex-1" />
      <button type="button" onClick={onPick} className="flex h-12 items-center justify-center bg-fg text-[15px] font-bold text-bg">
        다른 파일 선택
      </button>
    </div>
  );
}
