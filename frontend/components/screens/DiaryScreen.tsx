"use client";

import { useEffect, useRef, useState, type DragEvent, type ReactNode } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AppHeader } from "@/components/AppHeader";
import { Marker } from "@/components/landing/Marker";
import { LoginRequiredDialog } from "@/components/upload/LoginRequiredDialog";
import { Switch } from "@/components/upload/Switch";
import { DIARY_ACCEPT, clipTypeOf, diaryIssues, isClip, photoTypeOf } from "@/components/upload/photoCheck";
import type { CreatedPhotoProject } from "@/contracts/editing";
import { ApiError } from "@/lib/api";
import { loadMe, useMe } from "@/lib/auth";
import {
  completeUpload,
  createDiaryProject,
  createTravelProject,
  issueInputUploadUrls,
  projectLimitMessage,
  uploadToStorage,
} from "@/lib/editing";
import { PHOTO_STEPS } from "@/lib/flow";
import { bytes, clock2 } from "@/lib/format";
import { SiteFooter } from "@/components/landing/SiteFooter";
import { Scribble } from "@/components/ui/Mark";
import { EntryCards } from "@/components/upload/EntryCards";
import { ResultExamples } from "@/components/upload/ResultExamples";

type Mode = "travel" | "vlog";
/** 고른 사진·클립 하나. duration: 클립 길이(초), 읽는 중이면 undefined, 못 읽었으면 null. */
type Item = { id: number; file: File; url: string; clip: boolean; duration?: number | null };
type Upload = CreatedPhotoProject["uploads"][number];
type ItemState = { status: "wait" | "up" | "done" | "fail"; loaded: number };
type View = { k: "idle" } | { k: "uploading" } | { k: "error"; message: string; retryFailed?: boolean };
/** 만든 프로젝트와 올리기 진행. key가 같으면(같은 입력·메모·설정) 새로 만들지 않고 못 올린 것만 이어 올린다. */
type Created = { key: string; created: CreatedPhotoProject; uploads: Upload[]; issuedAt: number; done: Set<number> };

const PROMPT_MAX = 500;
/** 업로드 URL은 30분 뒤 만료된다. 받은 지 20분이 넘었으면 남은 입력의 URL을 다시 받는다. */
const REISSUE_MS = 20 * 60 * 1000;
const PRIMARY =
  "flex h-12 items-center justify-center rounded-[10px] bg-accent px-6 text-base font-bold text-accent-ink transition-transform active:scale-[0.98] disabled:bg-raised disabled:text-fg-muted disabled:active:scale-100";

const COPY: Record<
  Mode,
  {
    path: "/travel" | "/vlog";
    draftKey: string;
    title: [ReactNode, ReactNode];
    desc: string;
    empty: string;
    hint: string;
    promptLabel: string;
    placeholder: string;
    promptHelp: string;
    noPrompt: string | null;
    submit: string;
    placeNote: string;
  }
> = {
  travel: {
    path: "/travel",
    draftKey: "cutpick.travel.prompt",
    title: ["여행 사진·영상으로", <>영상과 일기를 <Scribble shape="circle">함께</Scribble></>],
    desc: "여행에서 찍은 사진과 짧은 영상, 짧은 메모를 주면 찍은 순서대로 이은 15~60초 세로 영상과 날짜별로 정리한 여행 일기를 만들어 드려요. 사진·영상과 메모에 없는 일은 지어내지 않아요.",
    empty: "여행 사진이나 영상을 3개 이상 올려 주세요",
    hint: "찍은 시각 순서로 이어 붙여요. 사진만 올려도 되고, 짧은 영상을 섞어도 돼요. 여기에 끌어다 놓아도 돼요.",
    promptLabel: "어떤 여행이었나요?",
    placeholder: "12월 초 2박 3일 부산 여행. 첫날 해운대에서 일출을 보고, 둘째 날 감천문화마을을 걸었어요",
    promptHelp: "언제, 어디서 무엇을 했는지 적으면 일기에 넣어요. 함께 간 사람 이름은 글에 쓰지 않도록 해요",
    noPrompt: "어떤 여행이었는지 적어 주세요",
    submit: "여행일지 만들기",
    placeNote: "사진·영상에 담긴 위치로 도시 이름(예: 부산)만 찾아 일기에 써요. 좌표는 저장하지 않아요. 아이폰에서 웹으로 올리면 위치가 빠질 수 있어요.",
  },
  vlog: {
    path: "/vlog",
    draftKey: "cutpick.vlog.prompt",
    title: ["하루 찍은 조각을", <><Scribble>브이로그</Scribble>와 일기로</>],
    desc: "그날 찍은 짧은 영상 여러 개를 올리면 찍은 순서대로 이은 15~60초 세로 브이로그와, 아침·낮·저녁으로 정리한 그날의 일기를 함께 만들어 드려요. 영상과 메모에 없는 일은 지어내지 않아요.",
    empty: "영상 1개 이상을 포함해 3개 이상 올려 주세요",
    hint: "찍은 시각 순서로 이어 붙여요. 영상이 1개 이상 있어야 하고, 사진을 섞어도 돼요. 여기에 끌어다 놓아도 돼요.",
    promptLabel: "어떤 하루였나요? (선택)",
    placeholder: "토요일 성수동 나들이. 아침엔 카페에 갔다가 오후엔 전시를 보고, 저녁엔 한강을 걸었어요",
    promptHelp: "적지 않아도 돼요. 무엇을 했는지 적으면 일기에 넣어요. 함께 있던 사람 이름은 글에 쓰지 않도록 해요",
    noPrompt: null,
    submit: "브이로그 만들기",
    placeNote: "영상·사진에 담긴 위치로 도시 이름(예: 서울)만 찾아 일기에 써요. 좌표는 저장하지 않아요. 집 근처라면 끄는 편이 좋아요.",
  },
};

/**
 * /travel(mode travel), /vlog(mode vlog): 사진·영상 클립 3~20개와 메모, 위치 보여 주기·흐리기 켜기/끄기로 만든다.
 * 여행일지에 사진만 있으면 사진 여행일지(POST /travel), 클립이 섞이면 POST /diary(style travel). 브이로그는 늘 POST /diary.
 * 입력마다 따로 올리고, 못 올린 것만 다시 올릴 수 있다. 모두 올리면 프로젝트 화면으로 넘어간다.
 */
export function DiaryScreen({ mode }: { mode: Mode }) {
  const t = COPY[mode];
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const ctrl = useRef<AbortController | null>(null);
  const createdRef = useRef<Created | null>(null);
  const nextId = useRef(1);
  const urls = useRef<string[]>([]);
  const [items, setItems] = useState<Item[]>([]);
  const [prog, setProg] = useState<Record<number, ItemState>>({});
  const [prompt, setPrompt] = useState("");
  const [showPlace, setShowPlace] = useState(mode === "travel");
  const [blur, setBlur] = useState(true);
  const [view, setView] = useState<View>({ k: "idle" });
  const [drag, setDrag] = useState(false);
  const [needLogin, setNeedLogin] = useState(false);
  /** 서버에 프로젝트를 만들었으면 그 id. 그 뒤로는 입력·메모·설정을 바꾸지 못하게 잠근다(바꾸면 새 프로젝트가 생겨 업로드 대기 프로젝트가 남고 한도를 쓴다). */
  const [createdId, setCreatedId] = useState<string | null>(null);
  /** 제출 연타로 프로젝트가 둘 생기지 않게 상태 갱신을 기다리지 않고 막는다. */
  const running = useRef(false);
  const me = useMe();

  useEffect(() => {
    const saved = sessionStorage.getItem(t.draftKey);
    if (saved) setPrompt(saved);
  }, [t.draftKey]);
  useEffect(() => {
    if (prompt) sessionStorage.setItem(t.draftKey, prompt);
    else sessionStorage.removeItem(t.draftKey);
  }, [prompt, t.draftKey]);

  useEffect(() => {
    const list = urls.current;
    return () => {
      ctrl.current?.abort();
      list.forEach((u) => URL.revokeObjectURL(u));
    };
  }, []);

  const busy = view.k === "uploading";
  const locked = busy || createdId !== null;
  const issues = diaryIssues(items, mode, t.empty);
  const text = prompt.trim();
  const needsPrompt = t.noPrompt !== null;
  const clips = items.filter((x) => x.clip);
  // 클립 길이를 읽는 중이면 3분·10분 검사를 할 수 없어 기다린다. 못 읽은 클립(null)은 작업자가 다시 본다
  const measuring = clips.some((x) => x.duration === undefined);
  const ready = issues.length === 0 && !measuring && (!needsPrompt || text.length > 0) && !busy;
  const clipSeconds = clips.reduce((sum, x) => sum + (x.duration ?? 0), 0);
  const totalBytes = items.reduce((sum, x) => sum + x.file.size, 0);
  const loadedBytes = items.reduce((sum, x) => sum + (prog[x.id]?.loaded ?? 0), 0);
  const pct = totalBytes ? Math.floor((loadedBytes / totalBytes) * 100) : 0;

  const add = (files: FileList | null) => {
    if (!files?.length || locked) return;
    const next = Array.from(files).map((file) => {
      const url = URL.createObjectURL(file);
      urls.current.push(url);
      return { id: nextId.current++, file, url, clip: isClip(file) };
    });
    setItems((prev) => [...prev, ...next]);
    setProg({});
    if (view.k === "error") setView({ k: "idle" });
  };
  const remove = (x: Item) => {
    if (locked) return;
    URL.revokeObjectURL(x.url);
    setItems((prev) => prev.filter((y) => y !== x));
    setProg({});
  };
  const setDuration = (id: number, duration: number | null) =>
    setItems((prev) => prev.map((x) => (x.id === id ? { ...x, duration } : x)));
  const mark = (id: number, s: ItemState) => setProg((prev) => ({ ...prev, [id]: s }));

  /** 만든 프로젝트를 버리고 다시 고를 수 있게 푼다. 버린 프로젝트는 업로드 대기로 남았다가 저장소 규칙이 지운다. */
  function restart() {
    createdRef.current = null;
    setCreatedId(null);
    setProg({});
    setView({ k: "idle" });
  }

  async function submit() {
    if (!ready || running.current) return;
    running.current = true;
    try {
      await upload();
    } finally {
      running.current = false;
    }
  }

  async function upload() {
    setView({ k: "uploading" });
    let me;
    try {
      me = await loadMe();
    } catch {
      setView({ k: "error", message: "서버에 연결할 수 없어요. 잠시 뒤 다시 시도해 주세요." });
      return;
    }
    if (!me) {
      setView({ k: "idle" });
      setNeedLogin(true);
      return;
    }
    if (!me.nickname) {
      setView({ k: "idle" });
      return; // 닉네임 창(헤더의 NicknameGate)이 열려 있다. 정한 뒤 다시 누른다
    }

    const c = new AbortController();
    ctrl.current = c;
    const list = items;
    const key = JSON.stringify([list.map((x) => x.id), text, showPlace, blur]);
    try {
      const prev = createdRef.current?.key === key ? createdRef.current : null;
      let cur: Created;
      if (prev) cur = prev;
      else {
        const reqItems = list.map((x) => ({
          filename: x.file.name,
          content_type: (x.clip ? clipTypeOf(x.file) : photoTypeOf(x.file))!,
          size_bytes: x.file.size,
        }));
        const created = list.some((x) => x.clip)
          ? await createDiaryProject({ style: mode, prompt: text, items: reqItems, show_place: showPlace, blur })
          : await createTravelProject({ prompt: text, photos: reqItems, show_place: showPlace, blur });
        cur = { key, created, uploads: [...created.uploads], issuedAt: Date.now(), done: new Set() };
        createdRef.current = cur;
        setCreatedId(created.project.id);
      }
      const id = cur.created.project.id;
      const done = cur.done;
      setProg(Object.fromEntries(list.map((x, i) => [x.id, done.has(i) ? { status: "done", loaded: x.file.size } : { status: "wait", loaded: 0 }])));

      let failed = 0;
      // 다시 올리기면 처음에 남은 입력의 URL을 새로 받는다(이전 URL이 실패 원인일 수 있다)
      let refresh = prev !== null;
      for (let i = 0; i < list.length; i++) {
        if (done.has(i)) continue;
        if (c.signal.aborted) return;
        if (refresh || Date.now() - cur.issuedAt > REISSUE_MS) {
          const names = list.flatMap((_, j) => (j >= i && !done.has(j) ? [cur.uploads[j].name] : []));
          const fresh = await issueInputUploadUrls(id, { names });
          for (const u of fresh.uploads) cur.uploads[cur.uploads.findIndex((x) => x.name === u.name)] = u;
          cur.issuedAt = Date.now();
          refresh = false;
        }
        const x = list[i];
        const u = cur.uploads[i];
        mark(x.id, { status: "up", loaded: 0 });
        try {
          await uploadToStorage(u.upload_url, u.upload_headers, x.file, (n) => mark(x.id, { status: "up", loaded: n }), c.signal);
          cur.done.add(i);
          mark(x.id, { status: "done", loaded: x.file.size });
        } catch {
          if (c.signal.aborted) return;
          failed++;
          mark(x.id, { status: "fail", loaded: 0 });
        }
      }
      if (c.signal.aborted) return;
      if (failed > 0) {
        setView({
          k: "error",
          message: `${failed}개를 올리지 못했어요. 네트워크를 확인한 뒤 못 올린 것만 다시 올려 주세요.`,
          retryFailed: true,
        });
        return;
      }
      await completeUpload(id);
      if (c.signal.aborted) return;
      sessionStorage.removeItem(t.draftKey);
      router.push(`/projects/${id}`);
    } catch (e) {
      if (c.signal.aborted) return;
      // 409: 프로젝트가 이미 업로드 대기를 지났다. 프로젝트 화면이 서버 상태를 다시 읽는다.
      if (e instanceof ApiError && e.status === 409 && createdRef.current) {
        router.push(`/projects/${createdRef.current.created.project.id}`);
        return;
      }
      if (e instanceof ApiError && e.status === 401) {
        setView({ k: "idle" });
        setNeedLogin(true);
        return;
      }
      const message =
        projectLimitMessage(e) ??
        (e instanceof ApiError && e.status === 422
          ? "사진·영상이나 메모가 올릴 수 있는 범위를 넘었어요. 개수·형식·크기와 글 길이를 확인해 주세요."
          : "업로드하지 못했어요. 잠시 뒤 다시 시도해 주세요.");
      setView({ k: "error", message });
    }
  }

  function cancel() {
    ctrl.current?.abort();
    setProg((prev) =>
      Object.fromEntries(Object.entries(prev).map(([k, s]) => [k, s.status === "up" ? { status: "wait", loaded: 0 } : s])),
    );
    setView({ k: "idle" });
  }

  const onDragOver = (e: DragEvent) => {
    if (locked || !e.dataTransfer.types.includes("Files")) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "copy";
    setDrag(true);
  };
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDrag(false);
    add(e.dataTransfer.files);
  };

  const hasClip = clips.length > 0;
  const missing =
    items.length === 0
      ? t.empty
      : issues.length > 0
        ? null
        : measuring
          ? "영상 길이를 확인하고 있어요"
          : needsPrompt && !text
            ? t.noPrompt
            : null;

  return (
    <>
      <AppHeader light stepper={{ step: 0, skipped: false, failedAt: -1, labels: PHOTO_STEPS }} />
      {/* 종이색 바탕. 입구 카드와 폼은 흰 판, 사진·영상 칸은 어두운 미디어 빈 */}
      <main id="main" className="scene flex flex-col bg-paper">
        <EntryCards active={mode} />
        <section className="mx-auto flex w-full max-w-[1320px] flex-col gap-8 px-5 py-10 md:px-10 md:py-16 lg:grid lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] lg:items-start lg:gap-14">
          <div className="flex flex-col gap-5">
            <Marker n="01" tc="00:00:00:00">사진·영상 올리기</Marker>
            <h1 className="m-0 font-display text-display-section text-ink">
              {t.title[0]}
              <br />
              {t.title[1]}
            </h1>
            <p className="m-0 text-[16px] leading-[1.7] text-fg-muted [text-wrap:pretty] md:text-[17px]">{t.desc}</p>
            <ul aria-label="올릴 수 있는 사진·영상" className="m-0 flex list-none flex-wrap gap-x-4 gap-y-1 p-0 text-[14px] text-fg-subtle">
              {[
                mode === "vlog" ? "영상 1개 이상, 모두 3~20개" : "사진·영상 3~20개",
                "MP4 · MOV · JPG · PNG · WEBP",
                "영상 1개 3분 · 2GB 이하",
                "영상 합계 10분 · 전체 4GB 이하",
                "사진 1장 15MB 이하",
              ].map((x) => (
                <li key={x} className="flex items-center gap-2">
                  <span aria-hidden="true" className="size-1 rounded-full bg-fg-subtle" />
                  {x}
                </li>
              ))}
            </ul>
          </div>

          <div className="flex min-w-0 flex-col gap-5">
          <form
            className="panel flex flex-col gap-6 rounded-2xl p-5 md:p-7"
            onSubmit={(e) => {
              e.preventDefault();
              void submit();
            }}
          >
            <input
              ref={input}
              type="file"
              accept={DIARY_ACCEPT}
              multiple
              hidden
              tabIndex={-1}
              aria-hidden="true"
              onChange={(e) => {
                add(e.target.files);
                e.target.value = "";
              }}
            />
            {me === null && (
              <p className="m-0 flex flex-wrap items-center justify-between gap-x-3 gap-y-1 rounded-xl border border-line bg-raised px-4 py-3 text-[14px] text-fg-muted">
                만들려면 로그인이 필요해요. 사진·영상은 로그인한 뒤에 골라 주세요.
                <Link href={`/login?next=${t.path}`} className="inline-flex min-h-11 items-center font-semibold text-fg underline underline-offset-[3px]">
                  로그인
                </Link>
              </p>
            )}
            <fieldset className="m-0 flex min-w-0 flex-col gap-3 border-0 p-0">
              <legend className="mb-3 p-0 text-[15px] font-semibold">
                사진·영상{" "}
                <span className="font-mono text-[13px] tabular-nums text-fg-muted">
                  {items.length} / 20
                </span>
              </legend>
              {items.length > 0 && (
                <span className="font-mono text-[13px] tabular-nums text-fg-muted">
                  사진 {items.length - clips.length} · 영상 {clips.length}
                  {hasClip && ` · 영상 길이 ${clock2(clipSeconds)}`} · {bytes(totalBytes)}
                </span>
              )}
              <div
                onDragOver={onDragOver}
                onDragLeave={() => setDrag(false)}
                onDrop={onDrop}
                className={`deck grid grid-cols-3 gap-2.5 rounded-xl border border-dashed p-2.5 sm:grid-cols-5 ${drag ? "border-accent-text" : "border-transparent"}`}
              >
                {items.map((x, i) => (
                  <Tile key={x.id} item={x} n={i + 1} state={prog[x.id]} busy={locked} onRemove={() => remove(x)} onDuration={(d) => setDuration(x.id, d)} />
                ))}
                {items.length < 20 && (
                  <button
                    type="button"
                    onClick={() => input.current?.click()}
                    disabled={locked}
                    className="flex aspect-square flex-col items-center justify-center gap-1 rounded-lg border border-dashed border-line-strong text-[13px] font-semibold text-fg-muted transition-colors duration-150 disabled:opacity-40 [@media(hover:hover)]:hover:bg-raised [@media(hover:hover)]:hover:text-fg"
                  >
                    <span aria-hidden="true" className="text-[22px] leading-none">
                      +
                    </span>
                    사진·영상 추가
                  </button>
                )}
              </div>
              <span className="text-[13px] text-fg-subtle">{t.hint}</span>
              {items.length > 0 && issues.length > 0 && (
                <ul aria-live="polite" className="m-0 flex list-none flex-col gap-1 p-0 text-[14px] font-medium text-danger">
                  {issues.map((m, i) => (
                    <li key={`${i}-${m}`}>
                      <span aria-hidden="true">! </span>
                      {m}
                    </li>
                  ))}
                </ul>
              )}
            </fieldset>

            <label className="flex flex-col gap-2 text-[15px] font-semibold">
              {t.promptLabel}
              <textarea
                name="prompt"
                rows={4}
                maxLength={PROMPT_MAX}
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                disabled={locked}
                required={needsPrompt}
                placeholder={t.placeholder}
                className="resize-y rounded-[10px] border border-line-strong bg-bg px-3.5 py-3 text-[15px] font-normal leading-[1.6] text-fg placeholder:text-fg-subtle"
              />
              <span className="flex justify-between gap-3 text-[13px] font-normal text-fg-subtle">
                <span>{t.promptHelp}</span>
                <span className="font-mono tabular-nums">
                  {prompt.length}/{PROMPT_MAX}
                </span>
              </span>
            </label>

            <div className="flex flex-col border-t border-line">
              <Switch
                label="찍은 위치를 도시 이름으로 보여 주기"
                checked={showPlace}
                onChange={setShowPlace}
                disabled={locked}
                note={showPlace ? t.placeNote : "위치를 쓰지 않아요. 장소는 메모에 적은 만큼만 일기에 들어가요."}
              />
              <Switch
                label="주인공 말고 얼굴·번호판 흐리기"
                checked={blur}
                onChange={setBlur}
                disabled={locked}
                danger={!blur}
                note={
                  blur
                    ? "여러 사진·영상에 가장 많이 나온 사람을 빼고 다른 얼굴과 번호판을 흐려요. 놓칠 수 있으니 결과를 확인해 주세요."
                    : "흐리지 않으면 모든 얼굴과 번호판이 그대로 보여요. 공유 전에 꼭 확인하세요."
                }
              />
            </div>

            {view.k === "error" && (
              <p role="alert" className="m-0 rounded-xl border border-danger bg-danger-soft px-4 py-3 text-sm font-medium text-danger">
                {view.message}
              </p>
            )}

            {view.k === "uploading" ? (
              <div className="flex flex-col gap-2.5">
                <div className="flex items-baseline justify-between gap-3">
                  {/* 화면 읽기 도구에는 하나씩 끝날 때만 읽힌다. 퍼센트는 진행 막대(progressbar)로 알 수 있다 */}
                  <span className="text-[15px] font-semibold" aria-live="polite">
                    올리는 중 · {Object.values(prog).filter((s) => s.status === "done").length}/{items.length}
                  </span>
                  <span className="font-mono text-[13px] tabular-nums text-fg-muted">
                    {pct}%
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
                <button
                  type="button"
                  onClick={cancel}
                  className="inline-flex min-h-11 items-center self-end text-[14px] text-fg-muted underline underline-offset-[3px]"
                >
                  취소
                </button>
              </div>
            ) : (
              <div className="flex flex-col gap-2">
                {createdId && (
                  <p className="m-0 flex flex-wrap items-center justify-between gap-x-3 gap-y-1 rounded-xl border border-line bg-raised px-4 py-3 text-[14px] text-fg-muted">
                    이미 만든 프로젝트에 이어서 올려요. 사진·영상이나 메모, 설정을 바꾸려면 처음부터 다시 만들어 주세요.
                    <button
                      type="button"
                      onClick={restart}
                      className="inline-flex min-h-11 items-center font-semibold text-fg underline underline-offset-[3px]"
                    >
                      처음부터 다시 만들기
                    </button>
                  </p>
                )}
                <button type="submit" disabled={!ready} className={PRIMARY}>
                  {view.k === "error"
                    ? view.retryFailed
                      ? "못 올린 것만 다시 올리기"
                      : "다시 시도"
                    : createdId
                      ? "이어서 올리기"
                      : t.submit}
                </button>
                {missing && <span className="text-center text-[13px] text-fg-muted">{missing}</span>}
                <span className="text-center text-[13px] text-fg-subtle">
                  만들기를 누르면{" "}
                  <Link href="/terms" className="underline underline-offset-[3px]">
                    이용 약관
                  </Link>
                  에 동의합니다. 영상에는 AI 음성 없이 배경음악이 들어가요.
                  {hasClip && " 말소리가 있는 장면은 원래 소리를 살려서, 함께 찍힌 다른 사람 목소리도 남을 수 있어요."}
                </span>
              </div>
            )}
          </form>
          <ResultExamples slug={mode} />
          </div>
        </section>
      </main>
      <SiteFooter />
      {needLogin && (
        <LoginRequiredDialog
          message="로그인 후 사진·영상을 올릴 수 있어요. 쓴 메모는 남지만 사진·영상은 로그인한 뒤 다시 골라 주세요."
          onLogin={() => router.push(`/login?next=${t.path}`)}
          onClose={() => setNeedLogin(false)}
        />
      )}
    </>
  );
}

/** 사진·클립 한 칸. 클립은 첫 프레임과 길이를 보이고, 마우스를 올리면 소리 없이 미리 재생한다. 올리는 중이면 아래에 진행 막대. */
function Tile({
  item,
  n,
  state,
  busy,
  onRemove,
  onDuration,
}: {
  item: Item;
  n: number;
  state?: ItemState;
  busy: boolean;
  onRemove: () => void;
  onDuration: (d: number | null) => void;
}) {
  const { file, url, clip, duration } = item;
  const name = `${n}번 ${clip ? "영상" : "사진"} ${file.name}`;
  const pct = state ? Math.floor((state.loaded / file.size) * 100) : 0;
  const fail = state?.status === "fail";
  const statusText =
    state?.status === "done" ? "올림" : state?.status === "up" ? `${pct}%` : fail ? "못 올림" : state?.status === "wait" ? "대기" : null;
  return (
    <div className={`relative aspect-square overflow-hidden rounded-lg border bg-media ${fail ? "border-danger" : "border-line"}`}>
      {clip ? (
        // #t=0.1은 Safari에서 첫 프레임을 그리게 하는 미디어 프래그먼트다
        <video
          src={`${url}#t=0.1`}
          muted
          playsInline
          loop
          preload="metadata"
          aria-label={`${name}${duration ? `, 길이 ${clock2(duration)}` : ""}`}
          onLoadedMetadata={(e) => {
            const d = e.currentTarget.duration;
            onDuration(Number.isFinite(d) && d > 0 ? d : null);
          }}
          onError={() => onDuration(null)}
          onPointerEnter={(e) => void e.currentTarget.play().catch(() => {})}
          onPointerLeave={(e) => e.currentTarget.pause()}
          className="absolute inset-0 size-full object-cover"
        />
      ) : photoTypeOf(file) ? (
        <img src={url} alt={name} className="absolute inset-0 size-full object-cover" />
      ) : (
        // 브라우저가 못 그리는 형식(HEIC 등)은 미리보기 대신 확장자를 보인다. 위 안내가 고칠 방법을 알린다
        <span role="img" aria-label={`${name}, 올릴 수 없는 형식`} className="absolute inset-0 grid place-items-center font-mono text-[12px] font-semibold uppercase text-white/70">
          {file.name.split(".").pop()}
        </span>
      )}
      <span className="absolute bottom-1 left-1 rounded-md bg-black/55 px-1.5 py-0.5 font-mono text-[10px] tabular-nums text-white">
        {clip ? (duration === undefined ? "길이 읽는 중" : duration === null ? "영상" : `▶ ${clock2(duration)}`) : bytes(file.size)}
      </span>
      {statusText && (
        <span
          className={`absolute left-1 top-1 rounded-md px-1.5 py-0.5 font-mono text-[10px] font-semibold tabular-nums text-white ${fail ? "bg-danger" : "bg-black/60"}`}
        >
          {statusText}
        </span>
      )}
      {state && state.status !== "wait" && (
        <span aria-hidden="true" className="absolute inset-x-0 bottom-0 h-1 bg-black/40">
          <span className={`block h-full ${fail ? "bg-danger" : "bg-accent-text"}`} style={{ width: `${fail ? 100 : pct}%` }} />
        </span>
      )}
      <button
        type="button"
        onClick={onRemove}
        disabled={busy}
        aria-label={`${name} 빼기`}
        className="absolute right-1 top-1 grid size-8 place-items-center rounded-full bg-black/60 text-[15px] text-white hover:bg-black/80 disabled:opacity-40"
      >
        <span aria-hidden="true">✕</span>
      </button>
    </div>
  );
}
