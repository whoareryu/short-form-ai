"use client";

import { useEffect, useRef, useState, type DragEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AppHeader } from "@/components/AppHeader";
import { Sticker } from "@/components/landing/Sticker";
import { EntryCards } from "@/components/screens/UploadScreen";
import { LoginRequiredDialog } from "@/components/upload/LoginRequiredDialog";
import { PHOTO_ACCEPT, photoIssues, photoTypeOf } from "@/components/upload/photoCheck";
import type { CreatedPhotoProject } from "@/contracts/editing";
import { ApiError } from "@/lib/api";
import { loadMe, useMe } from "@/lib/auth";
import { completeUpload, createPhotoProject, projectLimitMessage, uploadToStorage } from "@/lib/editing";
import { PHOTO_STEPS } from "@/lib/flow";
import { bytes } from "@/lib/format";

type Photo = { file: File; url: string };
type View = { k: "idle" } | { k: "uploading"; pct: number } | { k: "error"; message: string };

const PROMPT_MAX = 500;
const MAX_PHOTOS = 5;
const EXAMPLE = "성수동 카페 소소의 새 메뉴 말차 라떼를 홍보해 줘. 20대 직장인 대상";
const PRIMARY =
  "flex h-12 items-center justify-center rounded-md bg-accent px-6 text-base font-bold text-accent-ink transition-transform active:scale-[0.98] disabled:bg-raised disabled:text-fg-subtle disabled:active:scale-100";
/** 로그인하러 갔다 와도 쓴 설명이 남도록 이 탭에 잠시 둔다. 사진(File)은 담을 수 없다. */
const DRAFT_KEY = "cutpick.photo.prompt";

/** /photo: 사진 1~5장과 설명(prompt)으로 홍보 영상 프로젝트를 만든다. 사진을 모두 올리면 프로젝트 화면으로 넘어간다. */
export function PhotoPromoScreen() {
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const ctrl = useRef<AbortController | null>(null);
  /** 이 사진·설명으로 이미 만든 프로젝트. 업로드만 실패했으면 다시 시도할 때 새로 만들지 않는다. */
  const createdRef = useRef<{ photos: Photo[]; prompt: string; created: CreatedPhotoProject } | null>(null);
  const urls = useRef<string[]>([]);
  const [photos, setPhotos] = useState<Photo[]>([]);
  const [prompt, setPrompt] = useState("");
  const [view, setView] = useState<View>({ k: "idle" });
  const [drag, setDrag] = useState(false);
  const [needLogin, setNeedLogin] = useState(false);
  const me = useMe();

  useEffect(() => {
    const saved = sessionStorage.getItem(DRAFT_KEY);
    if (saved) setPrompt(saved);
  }, []);
  useEffect(() => {
    if (prompt) sessionStorage.setItem(DRAFT_KEY, prompt);
    else sessionStorage.removeItem(DRAFT_KEY);
  }, [prompt]);

  useEffect(() => {
    const list = urls.current;
    return () => {
      ctrl.current?.abort();
      list.forEach((u) => URL.revokeObjectURL(u));
    };
  }, []);

  const busy = view.k === "uploading";
  const issues = photoIssues(photos.map((p) => p.file));
  const text = prompt.trim();
  const ready = issues.length === 0 && text.length > 0 && !busy;

  const add = (files: FileList | null) => {
    if (!files?.length || busy) return;
    const next = Array.from(files).map((file) => {
      const url = URL.createObjectURL(file);
      urls.current.push(url);
      return { file, url };
    });
    setPhotos((prev) => [...prev, ...next]);
    if (view.k === "error") setView({ k: "idle" });
  };
  const remove = (p: Photo) => {
    URL.revokeObjectURL(p.url);
    setPhotos((prev) => prev.filter((x) => x !== p));
  };

  async function submit() {
    if (!ready) return;
    let me;
    try {
      me = await loadMe();
    } catch {
      setView({ k: "error", message: "서버에 연결할 수 없어요. 잠시 뒤 다시 시도해 주세요." });
      return;
    }
    if (!me) {
      setNeedLogin(true);
      return;
    }
    if (!me.nickname) return; // 닉네임 창(헤더의 NicknameGate)이 열려 있다. 정한 뒤 다시 누른다

    const c = new AbortController();
    ctrl.current = c;
    const total = photos.reduce((sum, p) => sum + p.file.size, 0);
    const loaded = photos.map(() => 0);
    setView({ k: "uploading", pct: 0 });
    const prev = createdRef.current;
    try {
      const created =
        prev && prev.photos === photos && prev.prompt === text
          ? prev.created
          : await createPhotoProject({
              prompt: text,
              photos: photos.map((p) => ({ filename: p.file.name, content_type: photoTypeOf(p.file)!, size_bytes: p.file.size })),
            });
      createdRef.current = { photos, prompt: text, created };
      for (let i = 0; i < photos.length; i++) {
        if (c.signal.aborted) return;
        const u = created.uploads[i];
        await uploadToStorage(
          u.upload_url,
          u.upload_headers,
          photos[i].file,
          (n) => {
            loaded[i] = n;
            setView({ k: "uploading", pct: Math.floor((loaded.reduce((a, b) => a + b, 0) / total) * 100) });
          },
          c.signal,
        );
      }
      if (c.signal.aborted) return;
      await completeUpload(created.project.id);
      if (c.signal.aborted) return;
      sessionStorage.removeItem(DRAFT_KEY);
      router.push(`/projects/${created.project.id}`);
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
          ? "사진이나 설명이 올릴 수 있는 범위를 넘었어요. 사진 형식·크기와 설명 길이를 확인해 주세요."
          : "업로드하지 못했어요. 잠시 뒤 다시 시도해 주세요.");
      setView({ k: "error", message });
    }
  }

  function cancel() {
    ctrl.current?.abort();
    setView({ k: "idle" });
  }

  const onDragOver = (e: DragEvent) => {
    if (busy || !e.dataTransfer.types.includes("Files")) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "copy";
    setDrag(true);
  };
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDrag(false);
    add(e.dataTransfer.files);
  };

  return (
    <>
      <AppHeader light stepper={{ step: 0, skipped: false, failedAt: -1, labels: PHOTO_STEPS }} />
      {/* 연분홍 + 코랄 컬러 섹션. 폼은 유리 카드 */}
      <main id="main" className="scene relative isolate flex flex-col overflow-hidden bg-[linear-gradient(180deg,var(--color-blush)_0%,var(--color-blush-hi)_100%)]">
        <span aria-hidden="true" className="absolute -bottom-24 -right-20 -z-[1] size-72 rounded-full bg-coral/85 md:size-[28rem]" />
        <Sticker kind="star" className="absolute right-[6%] top-6 -z-[1] size-16 text-bead md:size-24" />
        <EntryCards active="photo" />
        <section className="mx-auto flex w-full max-w-[1320px] flex-col gap-8 px-5 py-10 md:px-10 md:py-16 lg:grid lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] lg:items-start lg:gap-14">
          <div className="flex flex-col gap-5">
            <h1 className="mega m-0 text-[clamp(44px,6vw,84px)] text-ink">
              영상 제작,
              <br />
              <span className="text-coral-ink">사진 몇 장이면 돼요</span>
            </h1>
            <p className="m-0 text-[16px] leading-[1.7] text-fg-muted [text-wrap:pretty] md:text-[17px]">
              홍보할 상품이나 가게 사진과 한두 줄 설명을 주면, AI가 장면을 짜서 문구와 배경음악을 넣은 15~30초 세로 영상을
              만들어 드려요. 사진과 설명에 없는 내용은 지어내지 않아요.
            </p>
            <ul aria-label="올릴 수 있는 사진" className="m-0 flex list-none flex-wrap gap-x-4 gap-y-1 p-0 text-[14px] text-fg-subtle">
              {["사진 1~5장", "JPG · PNG · WEBP", "한 장 15MB 이하"].map((t) => (
                <li key={t} className="flex items-center gap-2">
                  <span aria-hidden="true" className="size-1 rounded-full bg-fg-subtle" />
                  {t}
                </li>
              ))}
            </ul>
          </div>

          <form
            className="glass flex flex-col gap-6 rounded-[12px] p-5 md:p-7"
            onSubmit={(e) => {
              e.preventDefault();
              void submit();
            }}
          >
            <input
              ref={input}
              type="file"
              accept={PHOTO_ACCEPT}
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
              <p className="m-0 flex flex-wrap items-center justify-between gap-x-3 gap-y-1 rounded-sm border border-line bg-raised px-4 py-3 text-[14px] text-fg-muted">
                만들려면 로그인이 필요해요. 사진은 로그인한 뒤에 골라 주세요.
                <Link href="/login?next=/photo" className="inline-flex min-h-11 items-center font-semibold text-fg underline underline-offset-[3px]">
                  로그인
                </Link>
              </p>
            )}
            <fieldset className="m-0 flex min-w-0 flex-col gap-3 border-0 p-0">
              <legend className="mb-3 p-0 text-[15px] font-semibold">
                사진 <span className="font-mono text-[13px] tabular-nums text-fg-muted">{photos.length} / {MAX_PHOTOS}</span>
              </legend>
              <div
                onDragOver={onDragOver}
                onDragLeave={() => setDrag(false)}
                onDrop={onDrop}
                className={`grid grid-cols-3 gap-2.5 rounded-sm border border-dashed p-2.5 sm:grid-cols-5 ${drag ? "border-accent-text bg-accent-soft" : "border-line-strong"}`}
              >
                {photos.map((p, i) => (
                  <div key={p.url} className="relative aspect-square overflow-hidden rounded-sm bg-media">
                    <img src={p.url} alt={`${i + 1}번 사진 ${p.file.name}`} className="absolute inset-0 size-full object-cover" />
                    <span className="absolute bottom-1 left-1 rounded-sm bg-black/55 px-1.5 py-0.5 font-mono text-[10px] tabular-nums text-white">
                      {bytes(p.file.size)}
                    </span>
                    <button
                      type="button"
                      onClick={() => remove(p)}
                      disabled={busy}
                      aria-label={`${i + 1}번 사진 빼기`}
                      className="absolute right-1 top-1 grid size-8 place-items-center rounded-full bg-black/60 text-[15px] text-white hover:bg-black/80 disabled:opacity-40"
                    >
                      <span aria-hidden="true">✕</span>
                    </button>
                  </div>
                ))}
                {photos.length < MAX_PHOTOS && (
                  <button
                    type="button"
                    onClick={() => input.current?.click()}
                    disabled={busy}
                    className="flex aspect-square flex-col items-center justify-center gap-1 rounded-sm bg-raised text-[13px] font-semibold text-fg-muted hover:text-fg disabled:opacity-40"
                  >
                    <span aria-hidden="true" className="text-[22px] leading-none">
                      +
                    </span>
                    사진 추가
                  </button>
                )}
              </div>
              <span className="text-[13px] text-fg-subtle">상품이 잘 보이는 사진을 골라 주세요. 여기에 끌어다 놓아도 돼요.</span>
              {photos.length > 0 && issues.length > 0 && (
                <ul aria-live="polite" className="m-0 flex list-none flex-col gap-1 p-0 text-[14px] font-medium text-danger">
                  {issues.map((t, i) => (
                    <li key={`${i}-${t}`}>
                      <span aria-hidden="true">! </span>
                      {t}
                    </li>
                  ))}
                </ul>
              )}
            </fieldset>

            <label className="flex flex-col gap-2 text-[15px] font-semibold">
              무엇을 홍보할까요?
              <textarea
                name="prompt"
                rows={4}
                maxLength={PROMPT_MAX}
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                disabled={busy}
                placeholder={EXAMPLE}
                className="resize-y rounded-sm border border-line-strong bg-bg px-3.5 py-3 text-[15px] font-normal leading-[1.6] text-fg placeholder:text-fg-subtle"
              />
              <span className="flex justify-between gap-3 text-[13px] font-normal text-fg-subtle">
                <span>가게·브랜드 이름, 대상, 방문·주문 방법을 적으면 문구에 넣어요</span>
                <span className="font-mono tabular-nums">
                  {prompt.length}/{PROMPT_MAX}
                </span>
              </span>
            </label>

            {view.k === "error" && (
              <p role="alert" className="m-0 rounded-sm border border-danger bg-danger-soft px-4 py-3 text-sm font-medium text-danger">
                {view.message}
              </p>
            )}

            {view.k === "uploading" ? (
              <div className="flex flex-col gap-2.5">
                <div className="flex items-baseline justify-between gap-3">
                  <span className="text-[15px] font-semibold">사진 올리는 중</span>
                  <span className="font-mono text-[13px] tabular-nums text-fg-muted" aria-live="polite">
                    {view.pct}%
                  </span>
                </div>
                <div
                  role="progressbar"
                  aria-label="업로드 진행률"
                  aria-valuenow={view.pct}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  className="h-1.5 overflow-hidden bg-sunken"
                >
                  <div className="h-full bg-accent-text" style={{ width: `${view.pct}%` }} />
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
                <button type="submit" disabled={!ready} className={PRIMARY}>
                  {view.k === "error" ? "다시 시도" : "홍보 영상 만들기"}
                </button>
                {(photos.length === 0 || (issues.length === 0 && !text)) && (
                  <span className="text-center text-[13px] text-fg-muted">
                    {photos.length === 0 ? "사진을 1장 이상 올려 주세요" : "무엇을 홍보할지 적어 주세요"}
                  </span>
                )}
                <span className="text-center text-[13px] text-fg-subtle">
                  만들기를 누르면{" "}
                  <Link href="/terms" className="underline underline-offset-[3px]">
                    이용 약관
                  </Link>
                  에 동의합니다. 영상에는 AI 음성이 들어갑니다.
                </span>
              </div>
            )}
          </form>
        </section>
      </main>
      {needLogin && (
        <LoginRequiredDialog
          message="로그인 후 사진을 올릴 수 있어요. 쓴 설명은 남지만 사진은 로그인한 뒤 다시 골라 주세요."
          onLogin={() => router.push("/login?next=/photo")}
          onClose={() => setNeedLogin(false)}
        />
      )}
    </>
  );
}
