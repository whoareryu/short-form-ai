"use client";

import { useEffect, useRef, useState, type DragEvent, type ReactNode } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AppHeader } from "@/components/AppHeader";
import { Logo } from "@/components/Logo";
import { Marker } from "@/components/landing/Marker";
import { HeroTimeline } from "@/components/upload/HeroTimeline";
import { SERVICE_DESCRIPTION } from "@/lib/brand";
import { ACCEPT, contentTypeOf, hintOf, issuesOf, readMeta, type Issue, type VideoMeta } from "@/components/upload/check";
import { LoginRequiredDialog } from "@/components/upload/LoginRequiredDialog";
import { ApiError } from "@/lib/api";
import { loadMe, useMe } from "@/lib/auth";
import {
  completeUpload,
  createProject,
  MULTIPART_THRESHOLD,
  projectLimitMessage,
  reissueUploadUrl,
  setTrainingConsent,
  uploadMultipart,
  uploadToStorage,
} from "@/lib/editing";
import { bytes, clock2 } from "@/lib/format";

type Picked = { file: File; type: string; url: string; meta: VideoMeta };
type View =
  | { k: "idle" }
  | { k: "checking" }
  | { k: "uploading"; p: Picked }
  | { k: "failed"; p: Picked; reason?: string; created: boolean } // created: 이 파일로 프로젝트를 이미 만들었다(다시 시도는 같은 프로젝트)
  | { k: "invalid"; name: string; issues: Issue[]; hint: string };
type Progress = { loaded: number; total: number; start: number };

const PROMPT_MAX = 500;
const PROMPT_DRAFT_KEY = "cutpick.video.prompt";
/** 예시 칩. 누르면 칸이 비었으면 그 문장을 넣고, 아니면 ", "로 이어 붙인다(500자를 넘으면 붙이지 않는다). */
const PROMPT_CHIPS = ["웃긴 장면 위주로", "30초 안팎으로", "주인공 나오는 장면 위주로", "정보만 짧게"];

const PRIMARY = "flex h-12 items-center justify-center rounded-[10px] bg-accent px-6 text-base font-bold text-accent-ink transition-transform active:scale-[0.98] disabled:bg-raised disabled:text-fg-muted disabled:active:scale-100";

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
  const createdRef = useRef<{ file: File; id: string; consent: boolean } | null>(null);
  const [needLogin, setNeedLogin] = useState(false);
  const [offline, setOffline] = useState(false);
  const [view, setView] = useState<View>({ k: "idle" });
  const [drag, setDrag] = useState<{ name?: string } | null>(null);
  const [progress, setProgress] = useState<Progress>({ loaded: 0, total: 0, start: 0 });
  /** AI 개선 동의(선택, 기본 끔). 프로젝트를 만들 때 함께 보낸다 */
  const [consent, setConsent] = useState(false);
  /** 숏폼 지시 문장(선택). 프로젝트를 만들 때만 보내고 그 뒤로는 바꿀 수 없다 */
  const [prompt, setPrompt] = useState("");

  useEffect(() => {
    const saved = sessionStorage.getItem(PROMPT_DRAFT_KEY);
    if (saved) setPrompt(saved);
  }, []);
  useEffect(() => {
    if (prompt) sessionStorage.setItem(PROMPT_DRAFT_KEY, prompt);
    else sessionStorage.removeItem(PROMPT_DRAFT_KEY);
  }, [prompt]);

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

  const me = useMe();
  /** 로그인하지 않은 것을 이미 알면 파일을 고르기 전에 로그인 안내를 띄운다(고른 파일을 로그인 뒤 다시 고르지 않게). */
  const pick = () => (me === null ? setNeedLogin(true) : input.current?.click());

  async function upload(p: Picked) {
    const c = new AbortController();
    ctrl.current = c;
    setProgress({ loaded: 0, total: p.file.size, start: performance.now() });
    setView({ k: "uploading", p });
    let sending = false; // 프로젝트를 만든 뒤(올리는 중)의 422는 파일 문제가 아니라 전송 문제다
    try {
      const prev = createdRef.current?.file === p.file ? createdRef.current : null;
      // 다시 시도할 때 동의를 바꿨으면 이미 만든 프로젝트에 반영한다
      if (prev && prev.consent !== consent) await setTrainingConsent(prev.id, { consent });
      const text = prompt.trim();
      const created = prev
        ? await reissueUploadUrl(prev.id)
        : await createProject({
            filename: p.file.name,
            content_type: p.type,
            size_bytes: p.file.size,
            // 동의했을 때만 보낸다(필드를 모르는 예전 백엔드가 모르는 키를 422로 거부해도 기본 업로드는 된다)
            ...(consent ? { training_consent: true } : {}),
            // 지시도 적었을 때만 보낸다(같은 이유)
            ...(text ? { prompt: text } : {}),
          });
      if (!prev) sessionStorage.removeItem(PROMPT_DRAFT_KEY);
      createdRef.current = { file: p.file, id: created.project.id, consent };
      sending = true;
      if (c.signal.aborted) return;
      const start = performance.now();
      const onProgress = (loaded: number, total: number) => setProgress({ loaded, total, start });
      if (p.file.size > MULTIPART_THRESHOLD) {
        // 큰 파일은 나눠 올린다(파트 병렬, 실패한 파트만 다시). 업로드 완료까지 함께 부른다
        await uploadMultipart(created.project.id, p.file, onProgress, c.signal);
      } else {
        await uploadToStorage(created.upload_url, created.upload_headers, p.file, onProgress, c.signal);
        if (c.signal.aborted) return;
        await completeUpload(created.project.id);
      }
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
      // 429: 사용자 한도(진행 중 프로젝트 수, 하루 생성 수). 영상 문제가 아니라 기다리면 된다
      const limit = projectLimitMessage(e);
      if (limit) {
        setView({ k: "invalid", name: p.file.name, issues: [{ label: "프로젝트 수", reason: limit }], hint: "" });
        dropUrl();
      } else if (e instanceof ApiError && e.status === 422 && sending) {
        // 나눠 올린 조각이 맞지 않았다(InvalidUpload). 다시 시도하면 처음부터 새로 올린다
        setView({ k: "failed", p, reason: "올린 영상 조각이 맞지 않았어요. 다시 시도하면 처음부터 올려요.", created: true });
      } else if (e instanceof ApiError && e.status === 422) {
        setView({
          k: "invalid",
          name: p.file.name,
          issues: [{ label: `파일 ${bytes(p.file.size)}`, reason: "크기나 이름이 올릴 수 있는 범위를 넘었어요" }],
          hint: "파일 이름을 짧게 바꾸거나 더 작은 크기로 내보낸 뒤 다시 올려 주세요.",
        });
        dropUrl();
      } else {
        setView({ k: "failed", p, created: createdRef.current?.file === p.file });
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
  // 프로젝트를 이미 만든 뒤의 실패는 다시 시도가 같은 프로젝트를 쓰므로 지시를 바꿀 수 없다. 만들기 전에 실패했으면 고칠 수 있다
  const promptLocked = busy || (view.k === "failed" && view.created);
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
      <Uploading p={view.p} pct={pct} text={eta(progress)} failed={view.k === "failed"} failedText={view.k === "failed" ? view.reason : undefined} onCancel={cancel} onRetry={() => void upload(view.p)} />
    );
  } else if (view.k === "invalid") panel = <Invalid {...view} onPick={pick} />;
  else panel = <Idle onPick={pick} disabled={view.k === "checking"} loggedOut={me === null} />;

  return (
    <>
      <AppHeader light stepper={{ step: 0, skipped: false, failedAt: -1 }} />
      <main id="main" className="scene flex flex-col bg-paper">
        {/* 종이색 바탕. 입구 카드는 흰 판, 놓기 칸은 어두운 편집기 판(소스 모니터) */}
        <EntryCards active="video" />
        <section className="mx-auto flex w-full max-w-[1320px] flex-col gap-8 px-5 py-10 md:px-10 md:py-16 lg:grid lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] lg:items-center lg:gap-14">
          <div className="flex flex-col gap-5">
            <Marker n="01" tc="00:00:00:00">소스 올리기</Marker>
            <h1 className="m-0 text-title-page text-ink">
              영상 편집,
              <br />
              AI에게 맡기세요
            </h1>
            <p className="m-0 text-[16px] leading-[1.7] text-fg-muted [text-wrap:pretty] md:text-[17px]">
              긴 영상을 올리면 AI가 볼 만한 구간을 고르고, 주인공이 아닌 얼굴은 가리고, 세로 화면에 자막까지 입혀
              숏폼 2~5편으로 편집해 드려요.
            </p>
            <ul aria-label="올릴 수 있는 영상" className="m-0 flex list-none flex-wrap gap-x-4 gap-y-1 p-0 text-[14px] text-fg-subtle">
              {["30분 이하", "1080p 이하", "처리 약 5~15분"].map((t) => (
                <li key={t} className="flex items-center gap-2">
                  <span aria-hidden="true" className="size-1 rounded-full bg-fg-subtle" />
                  {t}
                </li>
              ))}
            </ul>
            <PromptField value={prompt} onChange={setPrompt} disabled={promptLocked} />
            <ConsentCheck checked={consent} onChange={setConsent} disabled={busy} />
          </div>

          <div
            className="deck flex min-h-[320px] flex-col overflow-hidden rounded-2xl md:min-h-[420px]"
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
            <div aria-hidden="true" className="flex items-center justify-between border-b border-line px-4 py-2.5 text-[13px] text-fg-subtle">
              <span className="font-semibold text-fg-muted">소스 모니터</span>
              <span className="font-mono tabular-nums">{view.k === "uploading" || view.k === "failed" ? clock2(view.p.meta.duration) : "--:--"}</span>
            </div>
            <div className="flex flex-1 flex-col p-3 md:p-4">
            {offline && (
              <p role="alert" className="scene m-0 mb-3 rounded-xl border border-danger bg-surface px-4 py-3 text-sm font-medium text-danger">
                서버에 연결할 수 없어요. 잠시 뒤 다시 영상을 골라 주세요.
              </p>
            )}
            {panel}
            </div>
          </div>
        </section>

        {/* 타임라인 띠: 이 서비스가 하는 일(긴 영상에서 구간 고르기)을 어두운 편집기 판 위 타임라인으로 */}
        <section aria-labelledby="how" className="mx-auto w-full max-w-[1320px] px-5 md:px-10">
          <div className="deck flex flex-col gap-6 rounded-2xl px-5 py-8 md:px-8 md:py-10">
            <div className="flex flex-col gap-1.5 md:flex-row md:items-baseline md:justify-between md:gap-6">
              <h2 id="how" className="m-0 text-title-sub">
                고른 구간 하나가 세로 숏폼 하나가 돼요
              </h2>
              <p className="m-0 text-[15px] text-fg-muted">
                영상 올리기 → 주인공 고르고 자막 확인 → 숏폼 받기. 편집 프로그램을 몰라도 괜찮아요.
              </p>
            </div>
            <HeroTimeline />
          </div>
        </section>

        <section aria-labelledby="faq" className="mx-auto flex w-full max-w-[1320px] flex-col gap-5 px-5 py-14 md:grid md:grid-cols-[minmax(0,4fr)_minmax(0,7fr)] md:gap-10 md:px-10 md:py-20">
          <h2 id="faq" className="m-0 text-title-sub text-ink">
            자주 묻는 질문
          </h2>
          <div className="flex flex-col border-t border-line">
            {FAQ.map(([q, a]) => (
              <details key={q} className="group border-b border-line py-4">
                <summary className="flex min-h-7 cursor-pointer list-none items-center justify-between gap-4 font-semibold [&::-webkit-details-marker]:hidden">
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
      </main>

      <footer className="border-t border-line">
        <div className="mx-auto flex max-w-[1320px] flex-col gap-2 px-5 py-8 md:flex-row md:items-center md:justify-between md:px-10">
          <Logo small />
          <p className="m-0 text-sm text-fg-subtle">{SERVICE_DESCRIPTION}</p>
        </div>
      </footer>
      {needLogin && <LoginRequiredDialog onLogin={() => router.push("/login?next=/video")} onClose={() => setNeedLogin(false)} />}
    </>
  );
}

/** 숏폼 지시 문장(선택). 파일을 고르면 바로 프로젝트를 만들므로 고르기 전에 보이는 자리에 둔다. */
function PromptField({ value, onChange, disabled }: { value: string; onChange: (v: string) => void; disabled: boolean }) {
  const add = (chip: string) => {
    const next = value.trim() ? `${value.trimEnd()}, ${chip}` : chip;
    if (next.length <= PROMPT_MAX) onChange(next);
  };
  return (
    <div className="flex flex-col gap-2.5">
      <label className="flex flex-col gap-2 text-[15px] font-semibold text-fg">
        이렇게 만들어 줘(선택)
        <textarea
          name="prompt"
          rows={2}
          maxLength={PROMPT_MAX}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          disabled={disabled}
          placeholder="예: 웃긴 장면만 30초 안팎으로"
          aria-describedby="prompt-help"
          className="resize-y rounded-[10px] border border-line-strong bg-surface px-3.5 py-3 text-[15px] font-normal leading-[1.6] text-fg placeholder:text-fg-subtle disabled:opacity-60"
        />
      </label>
      <span id="prompt-help" className="flex justify-between gap-3 text-[13px] text-fg-subtle">
        <span>원하는 장면·분위기·길이를 적어 주세요. 이름·연락처는 적지 마세요</span>
        <span className="flex-none font-mono tabular-nums">
          {value.length}/{PROMPT_MAX}
        </span>
      </span>
      <ul aria-label="예시 요청" className="m-0 flex list-none flex-wrap gap-2 p-0">
        {PROMPT_CHIPS.map((c) => (
          <li key={c}>
            <button
              type="button"
              onClick={() => add(c)}
              disabled={disabled}
              className="inline-flex min-h-11 items-center rounded-full border border-line-strong px-3.5 text-[14px] text-fg-muted transition-colors disabled:opacity-60 [@media(hover:hover)]:enabled:hover:border-accent-text [@media(hover:hover)]:enabled:hover:text-fg"
            >
              {c}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** AI 개선 동의(선택). 파일을 고르면 바로 올라가므로 고르기 전에 보이는 자리에 둔다. */
function ConsentCheck({ checked, onChange, disabled }: { checked: boolean; onChange: (v: boolean) => void; disabled: boolean }) {
  return (
    <label className="flex cursor-pointer items-start gap-2.5 text-[14px] leading-[1.6] text-fg-muted has-[:disabled]:cursor-default has-[:disabled]:opacity-60">
      <input
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
        className="mt-1 size-4 flex-none accent-accent"
      />
      <span>
        내 영상과 평가를 CutPick AI 개선에 쓰는 데 동의해요(선택). 언제든 끌 수 있어요.{" "}
        <Link href="/privacy" className="underline underline-offset-[3px]">
          자세히
        </Link>
      </span>
    </label>
  );
}

const ENTRIES = [
  { key: "video", href: "/video", title: "영상 편집", desc: "긴 영상 → 숏폼 2~5편" },
  { key: "photo", href: "/photo", title: "영상 제작", desc: "사진 1~5장 → 홍보 영상" },
  { key: "travel", href: "/travel", title: "여행일지", desc: "사진·영상 3~20개 → 영상과 일기" },
  { key: "vlog", href: "/vlog", title: "브이로그", desc: "하루 찍은 영상 → 브이로그와 일기" },
] as const;

/** 첫 화면 입구 넷(둥근 카드). 지금 화면의 입구는 선택된 모양(강조 노랑 테두리)으로, 다른 입구는 그 화면으로 가는 링크다. 종이색 바탕 위에 둔다. */
export function EntryCards({ active }: { active: (typeof ENTRIES)[number]["key"] }) {
  return (
    <nav aria-labelledby="new-project" className="mx-auto flex w-full max-w-[1320px] flex-col gap-3 px-5 pt-8 md:px-10 md:pt-10">
      <h2 id="new-project" className="m-0 text-[14px] font-semibold text-fg-muted">
        무엇을 만들까요?
      </h2>
      <ul className="m-0 grid list-none grid-cols-2 gap-2 p-0 md:max-w-[1200px] md:grid-cols-4 md:gap-3">
        {ENTRIES.map((e) => {
          const on = e.key === active;
          return (
            <li key={e.key} className="flex">
              <a
                href={e.href}
                aria-current={on ? "page" : undefined}
                className={`panel flex flex-1 flex-col gap-1 rounded-[10px] px-4 py-3.5 text-fg no-underline md:px-5 md:py-4 border-2 transition-[border-color] duration-150 ${on ? "border-accent-text" : "border-transparent [@media(hover:hover)]:hover:border-line-strong"}`}
              >
                <strong className="text-[15px] font-bold md:text-base">{e.title}</strong>
                <span className="text-[13px] text-fg-muted md:text-[14px]">{e.desc}</span>
              </a>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

const FAQ: [string, string][] = [
  ["어떤 영상을 올릴 수 있나요?", "MP4, MOV, WEBM 형식의 30분 이하, 1080p 이하 영상을 하나씩 올릴 수 있어요."],
  ["만드는 데 얼마나 걸리나요?", "보통 5~15분 걸려요. 창을 닫아도 처리 페이지 링크로 다시 들어오면 이어서 볼 수 있어요."],
  ["다른 사람 얼굴이 나와도 괜찮나요?", "주인공이 아닌 얼굴과 자동차 번호판은 기본으로 흐리게 가려져요. 원하면 끌 수도 있어요. 번호판은 놓칠 수 있으니 공유 전에 확인해 주세요."],
  ["올린 영상은 어떻게 되나요?", "영상을 만드는 데만 쓰고, 일정 기간이 지나면 자동으로 삭제돼요."],
];

function Idle({ onPick, disabled, loggedOut }: { onPick: () => void; disabled: boolean; loggedOut: boolean }) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-4 rounded-xl border border-dashed border-line-strong px-5 py-10 text-center md:gap-5">
      <span aria-hidden="true" className="grid size-12 place-items-center rounded-full bg-accent text-accent-ink md:size-14">
        <Arrow />
      </span>
      <div className="hidden flex-col items-center gap-2 text-center md:flex">
        <strong className="text-[22px] font-bold tracking-[-0.02em]">영상을 여기에 끌어다 놓으세요</strong>
        <span className="text-[15px] text-fg-muted">MP4 · MOV · WEBM, 파일 하나씩 올릴 수 있어요</span>
      </div>
      <button type="button" className={PRIMARY} onClick={onPick} disabled={disabled} aria-busy={disabled || undefined}>
        {loggedOut ? (
          "로그인하고 영상 고르기"
        ) : (
          <>
            <span className="md:hidden">영상 선택</span>
            <span className="hidden md:inline">내 컴퓨터에서 영상 고르기</span>
          </>
        )}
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
    <div className="flex flex-1 flex-col items-center justify-center gap-4 rounded-xl border-2 border-accent-text bg-accent-soft px-5 text-center">
      <span aria-hidden="true" className="grid size-14 place-items-center rounded-full bg-accent text-accent-ink">
        <Arrow down />
      </span>
      <strong className="text-[22px] font-bold tracking-[-0.02em]">놓으면 바로 확인을 시작해요</strong>
      {name && <span className="text-[14px] text-fg-muted">{name}</span>}
    </div>
  );
}

function Uploading(props: {
  p: Picked;
  pct: number;
  text: string;
  failed: boolean;
  failedText?: string; // 없으면 기본 실패 문구
  onCancel: () => void;
  onRetry: () => void;
}) {
  const { p, pct, text, failed, failedText, onCancel, onRetry } = props;
  return (
    <div className="flex flex-1 flex-col gap-6 p-2 md:p-3">
      <div className="flex items-center gap-[18px]">
        <div className="relative aspect-video w-32 flex-none overflow-hidden rounded-lg border border-line bg-media">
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
          <span className="font-mono text-[12px] tabular-nums text-fg-muted">
            {clock2(p.meta.duration)} · {p.meta.width}×{p.meta.height} · {bytes(p.file.size)}
          </span>
        </div>
      </div>
      <ul className="m-0 flex list-none flex-wrap gap-x-4 gap-y-1 p-0">
        {["길이 30분 이하", "해상도 1080p"].map((t) => (
          <li key={t} className="text-[13px] font-semibold text-fg-muted">
            <span aria-hidden="true" className="text-accent-text">✓ </span>
            {t}
          </li>
        ))}
      </ul>
      <div className="flex-1" />
      {failed ? (
        <div role="alert" className="flex flex-col gap-3">
          <span className="text-[15px] font-semibold text-danger">
            <span aria-hidden="true">✕ </span>{failedText ?? "업로드를 시작하지 못했어요. 잠시 뒤 다시 시도해 주세요."}
          </span>
          <button type="button" className={PRIMARY} onClick={onRetry}>
            다시 시도
          </button>
        </div>
      ) : (
        <div className="flex flex-col gap-2.5">
          <div className="flex items-baseline justify-between gap-3">
            <span className="text-[15px] font-semibold">업로드 중</span>
            <span className="font-mono text-[13px] tabular-nums text-fg-muted" aria-live="polite">
              {text}
            </span>
          </div>
          <div
            role="progressbar"
            aria-label="업로드 진행률"
            aria-valuenow={pct}
            aria-valuemin={0}
            aria-valuemax={100}
            className="h-1.5 overflow-hidden bg-sunken"
          >
            <div className="h-full bg-accent-text" style={{ width: `${pct}%` }} />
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
      className="scene flex flex-1 flex-col gap-[22px] rounded-xl border border-danger bg-surface p-5 md:p-7"
    >
      <div className="flex flex-col gap-1.5">
        <strong className="text-[20px] font-bold tracking-[-0.02em]">이 영상은 올릴 수 없어요</strong>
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
      <button type="button" onClick={onPick} className="flex h-12 items-center justify-center rounded-[10px] bg-fg text-[15px] font-bold text-bg transition-transform active:scale-[0.98]">
        다른 파일 선택
      </button>
    </div>
  );
}

/** 올리기·놓기 화살표(선 굵기 2). 글자 기호 대신 그린 아이콘을 쓴다. */
function Arrow({ down = false }: { down?: boolean }) {
  return (
    <svg viewBox="0 0 24 24" className={`size-6 ${down ? "rotate-180" : ""}`} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M12 19V5M6 11l6-6 6 6" />
    </svg>
  );
}
