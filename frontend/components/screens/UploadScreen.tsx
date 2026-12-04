"use client";

import { useEffect, useRef, useState, type DragEvent, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { AppHeader } from "@/components/AppHeader";
import { Logo } from "@/components/Logo";
import { SERVICE_DESCRIPTION } from "@/lib/brand";
import { ACCEPT, contentTypeOf, hintOf, issuesOf, readMeta, type Issue, type VideoMeta } from "@/components/upload/check";
import { LoginRequiredDialog } from "@/components/upload/LoginRequiredDialog";
import { ApiError } from "@/lib/api";
import { loadMe } from "@/lib/auth";
import { completeUpload, createProject, reissueUploadUrl, uploadToStorage } from "@/lib/editing";
import { bytes, clock2 } from "@/lib/format";

type Picked = { file: File; type: string; url: string; meta: VideoMeta };
type View =
  | { k: "idle" }
  | { k: "checking" }
  | { k: "uploading"; p: Picked }
  | { k: "failed"; p: Picked }
  | { k: "invalid"; name: string; issues: Issue[]; hint: string };
type Progress = { loaded: number; total: number; start: number };

const PRIMARY = "flex h-[52px] items-center justify-center rounded-xl bg-fg px-7 text-base font-bold text-bg transition hover:-translate-y-px hover:opacity-90";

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
  /** 이 파일로 이미 만든 프로젝트. 다시 시도할 때 새로 만들지 않고 업로드 URL만 다시 받는다. */
  const createdRef = useRef<{ file: File; id: string } | null>(null);
  const [needLogin, setNeedLogin] = useState(false);
  const [offline, setOffline] = useState(false);
  const [view, setView] = useState<View>({ k: "idle" });
  const [drag, setDrag] = useState<{ name?: string } | null>(null);
  const [progress, setProgress] = useState<Progress>({ loaded: 0, total: 0, start: 0 });

  const dropUrl = () => {
    if (urlRef.current) URL.revokeObjectURL(urlRef.current);
    urlRef.current = null;
  };
  useEffect(() => {
    return () => {
      ctrl.current?.abort();
      dropUrl();
    };
  }, []);

  const pick = () => input.current?.click();

  async function upload(p: Picked) {
    const c = new AbortController();
    ctrl.current = c;
    setProgress({ loaded: 0, total: p.file.size, start: performance.now() });
    setView({ k: "uploading", p });
    try {
      const prev = createdRef.current?.file === p.file ? createdRef.current : null;
      const created = prev
        ? await reissueUploadUrl(prev.id)
        : await createProject({ filename: p.file.name, content_type: p.type, size_bytes: p.file.size });
      createdRef.current = { file: p.file, id: created.project.id };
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
      // 409: 프로젝트가 이미 업로드 대기를 지났다. 프로젝트 화면이 서버 상태를 다시 읽어 맞는 화면을 보여 준다.
      if (e instanceof ApiError && e.status === 409 && createdRef.current?.file === p.file) {
        router.push(`/projects/${createdRef.current.id}`);
        return;
      }
      if (e instanceof ApiError && e.status === 401) {
        // 고른 뒤 세션이 끝났다
        setView({ k: "idle" });
        dropUrl();
        setNeedLogin(true);
        return;
      }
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
    // 고른 순간 로그인 여부를 본다. 아직 읽는 중이면 끝날 때까지 기다린다.
    let me;
    try {
      me = await loadMe();
    } catch {
      setOffline(true); // 서버에 닿지 못했다. 로그인 안내가 아니라 연결 안내를 띄운다
      return;
    }
    setOffline(false);
    if (!me) {
      setNeedLogin(true);
      return;
    }
    if (!me.nickname) return; // 닉네임 창(헤더의 NicknameGate)이 열려 있다. 정한 뒤 다시 고른다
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
      <main id="main" className="flex flex-col">
        <div className="hero-band">
        <section className="mx-auto flex max-w-[1200px] flex-col gap-7 px-5 py-10 md:px-10 md:py-20 lg:grid lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] lg:items-center lg:gap-14">
          <div className="flex flex-col gap-5 md:gap-6">
            <span className="w-fit rounded-lg bg-surface/75 px-3 py-1.5 text-[13px] font-bold text-accent">AI 숏폼 편집 · 9:16 세로 영상</span>
            <h1 className="m-0 font-head text-[42px] font-black leading-[1.1] tracking-[-0.045em] md:text-[64px] md:leading-[1.06]">
              긴 영상 하나로
              <br />
              숏폼 다섯 개까지
            </h1>
            <p className="m-0 text-[16px] leading-[1.7] text-fg-muted [text-wrap:pretty] md:text-[18px]">
              영상을 올리면 AI가 주인공을 찾아 다른 얼굴과 번호판은 가리고, 이야기 흐름에 맞춰 9:16 숏폼 2~5개로 잘라
              자막까지 입혀 드려요.
            </p>
            <ul aria-label="올릴 수 있는 영상" className="m-0 flex list-none flex-wrap gap-2 p-0">
              {["10분 이하 영상", "1080p 이하", "처리 약 5~15분"].map((t) => (
                <li key={t} className="rounded-lg border border-glass-line glass px-3.5 py-2 text-[14px] text-fg-muted">
                  {t}
                </li>
              ))}
            </ul>
          </div>

          <div
            className="flex min-h-[300px] flex-col md:min-h-[460px]"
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
            {offline && (
              <p role="alert" className="m-0 mb-3 rounded-lg border border-danger bg-danger-soft px-4 py-3 text-sm font-medium text-danger">
                서버에 연결할 수 없어요. 잠시 뒤 다시 영상을 골라 주세요.
              </p>
            )}
            {panel}
          </div>
        </section>
        </div>

        <div className="mx-auto flex w-full max-w-[1200px] flex-col gap-16 px-5 py-16 md:gap-24 md:px-10 md:py-24">

        <section aria-labelledby="how" className="flex flex-col gap-8">
          <div className="flex flex-col gap-2 text-center">
            <h2 id="how" className="m-0 text-[26px] tracking-[-0.03em] md:text-[30px]">
              세 단계면 끝나요
            </h2>
            <p className="m-0 text-fg-muted">편집 프로그램을 몰라도 괜찮아요</p>
          </div>
          <ol className="m-0 grid list-none grid-cols-1 gap-4 p-0 md:grid-cols-3 md:gap-5">
            {HOW.map(([t, d], i) => (
              <li key={t} className="flex flex-col gap-3 rounded-card border border-line bg-surface p-6 transition hover:-translate-y-0.5 hover:border-line-strong md:p-7">
                <span aria-hidden="true" className="grid size-10 place-items-center rounded-xl bg-accent-soft font-black text-accent">
                  {i + 1}
                </span>
                <strong className="text-[18px]">{t}</strong>
                <span className="leading-[1.65] text-fg-muted">{d}</span>
              </li>
            ))}
          </ol>
        </section>

        <section aria-labelledby="faq" className="mx-auto flex w-full max-w-[760px] flex-col gap-6">
          <h2 id="faq" className="m-0 text-center text-[26px] tracking-[-0.03em] md:text-[30px]">
            자주 묻는 질문
          </h2>
          <div className="flex flex-col gap-2.5">
            {FAQ.map(([q, a]) => (
              <details key={q} className="group rounded-2xl border border-line bg-surface px-5 py-4 md:px-6">
                <summary className="flex min-h-7 cursor-pointer list-none items-center justify-between gap-4 font-bold [&::-webkit-details-marker]:hidden">
                  {q}
                  <span aria-hidden="true" className="text-fg-subtle transition-transform group-open:rotate-45">
                    +
                  </span>
                </summary>
                <p className="m-0 mt-3 leading-[1.7] text-fg-muted">{a}</p>
              </details>
            ))}
          </div>
        </section>
        </div>
      </main>

      {/* 맺음 띠: 아래로 갈수록 하늘색이 짙어지고, 큰 서비스 이름이 옅게 깔린다 */}
      <footer className="relative overflow-hidden bg-[linear-gradient(180deg,var(--color-bg)_0%,var(--hero-mid)_55%,var(--hero-to)_100%)]">
        <div className="mx-auto flex max-w-[1200px] flex-col gap-2 px-5 pb-[15vw] pt-10 md:px-10">
          <Logo />
          <p className="m-0 text-sm text-fg-muted">{SERVICE_DESCRIPTION}</p>
        </div>
        <span
          aria-hidden="true"
          className="pointer-events-none absolute inset-x-0 -bottom-[0.3em] select-none text-center font-head text-[22vw] font-black leading-none tracking-[-0.06em] text-white/50 dark:text-white/[0.06]"
        >
          CutPick
        </span>
      </footer>
      {needLogin && <LoginRequiredDialog onLogin={() => router.push("/login?next=/")} onClose={() => setNeedLogin(false)} />}
    </>
  );
}

const HOW: [string, string][] = [
  ["영상 올리기", "10분 이하 영상을 끌어다 놓으면 길이와 해상도를 확인한 뒤 바로 분석을 시작해요."],
  ["주인공 고르고 자막 확인", "찾은 얼굴 중 주인공을 누르고, 받아 적은 자막에서 틀린 글자만 고쳐요."],
  ["숏폼 받기", "9:16 숏폼 2~5개가 완성돼요. 내 계정에서 바로 내려받으세요."],
];

const FAQ: [string, string][] = [
  ["어떤 영상을 올릴 수 있나요?", "MP4, MOV, WEBM 형식의 10분 이하, 1080p 이하 영상을 하나씩 올릴 수 있어요."],
  ["만드는 데 얼마나 걸리나요?", "보통 5~15분 걸려요. 창을 닫아도 처리 페이지 링크로 다시 들어오면 이어서 볼 수 있어요."],
  ["다른 사람 얼굴이 나와도 괜찮나요?", "주인공이 아닌 얼굴과 자동차 번호판은 기본으로 흐리게 가려져요. 원하면 끌 수도 있어요."],
  ["올린 영상은 어떻게 되나요?", "숏폼을 만드는 데만 쓰고, 일정 기간이 지나면 자동으로 삭제돼요."],
];

function Idle({ onPick, disabled }: { onPick: () => void; disabled: boolean }) {
  return (
    <div
      className="flex flex-1 flex-col items-center justify-center gap-4 rounded-[24px] border-2 border-dashed border-accent/40 glass px-5 py-10 text-center md:gap-5"
    >
      <span
        aria-hidden="true"
        className="grid size-14 place-items-center rounded-2xl bg-accent-soft text-[24px] font-bold text-accent md:size-[72px] md:text-[28px]"
      >
        ↑
      </span>
      <div className="hidden flex-col items-center gap-2 text-center md:flex">
        <strong className="text-[26px] font-bold tracking-[-0.02em]">영상을 여기에 끌어다 놓으세요</strong>
        <span className="text-[15px] text-fg-muted">MP4 · MOV · WEBM, 파일 하나씩 올릴 수 있어요</span>
      </div>
      <button type="button" className={PRIMARY} onClick={onPick} disabled={disabled} aria-busy={disabled || undefined}>
        <span className="md:hidden">영상 선택</span>
        <span className="hidden md:inline">내 컴퓨터에서 영상 고르기</span>
      </button>
      <span className="text-[13px] text-fg-muted md:hidden">갤러리나 파일에서 골라 주세요</span>
      <span className="hidden text-[13px] text-fg-subtle md:inline" aria-live="polite">
        {disabled ? "길이와 해상도를 확인하고 있어요" : "올리기 전에 길이와 해상도를 먼저 확인해요"}
      </span>
    </div>
  );
}

function DragOver({ name }: { name?: string }) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-4 rounded-[24px] border-2 border-solid border-accent bg-accent-soft px-5 text-center">
      <span aria-hidden="true" className="grid size-[72px] place-items-center rounded-2xl bg-accent text-[26px] font-bold text-accent-ink">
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
    <div className="flex flex-1 flex-col gap-6 rounded-[24px] border border-glass-line glass p-5 md:p-7">
      <div className="flex items-center gap-[18px]">
        <div className="relative aspect-video w-32 flex-none overflow-hidden rounded-xl bg-media">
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
          <li key={t} className="rounded-lg bg-accent-soft px-3 py-[7px] text-[13px] font-semibold text-accent">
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
            className="h-2 overflow-hidden rounded-full bg-accent-soft"
          >
            <div className="h-full rounded-full bg-accent" style={{ width: `${pct}%` }} />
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
      className="flex flex-1 flex-col gap-[22px] rounded-[24px] border-[1.5px] border-danger bg-danger-soft p-5 md:p-7"
    >
      <div className="flex flex-col gap-1.5">
        <strong className="text-[22px] font-bold tracking-[-0.02em]">이 영상은 올릴 수 없어요</strong>
        <span className="break-all text-[14px] text-fg-muted">{name}</span>
      </div>
      <ul className="m-0 flex list-none flex-col border-t border-line p-0">
        {issues.map((i) => (
          <li key={i.label} className="flex flex-wrap justify-between gap-x-3 border-b border-line py-3 text-[14px]">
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
      <button type="button" onClick={onPick} className="flex h-12 items-center justify-center rounded-xl bg-fg text-[15px] font-bold text-bg">
        다른 파일 선택
      </button>
    </div>
  );
}
