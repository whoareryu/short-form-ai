"use client";

import { useEffect, useRef, useState } from "react";
import type { ScreenProps } from "@/components/screens/types";
import { WorkScene } from "@/components/WorkScene";
import { ApiError } from "@/lib/api";
import type { Project } from "@/contracts/editing";
import { getProject, mergePersons, resetPersons, selectProtagonist, splitPerson } from "@/lib/editing";

const label = (i: number) => `인물 ${String(i + 1).padStart(2, "0")}`;

/**
 * 3a/3b: awaiting_protagonist. 여러 명을 고르면 같은 인물로 합친다.
 * 백엔드가 인물별 등장 시간을 주지 않아 시안의 "4:12" 줄(과 aria-label의 "등장 4:12")은 뺐다.
 * 3c 로딩 스켈레톤은 따로 두지 않고, 썸네일이 오기 전까지 타일 배경(surface)이 스켈레톤 역할을 한다.
 * "같은 사람 합치기" 모드는 주인공 선택과 따로 고른다(mergeSel). 합친 묶음은 카드에 구성원 썸네일을 모두 보여
 * 잘못 합친 낯선 얼굴(주인공이 되면 블러되지 않는다)을 알아보게 한다.
 * "다른 사람 떼어 내기" 모드는 인물 하나를 펼쳐 트랙 썸네일 중 다른 사람 얼굴을 골라 새 인물로 뗀다(splitSel).
 * 트랙 목록이 없는 예전 결과(tracks: [])는 나눌 수 없어 모드 버튼을 숨긴다.
 */
export function ProtagonistScreen({ project, onChange }: ScreenProps) {
  const [sel, setSel] = useState<string[]>([]);
  const [blur, setBlur] = useState(project.blur_enabled);
  const [reframe, setReframe] = useState(project.reframe_enabled);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ title: string; body: string } | null>(null);
  const [mode, setMode] = useState<"pick" | "merge" | "split">("pick");
  const [mergeSel, setMergeSel] = useState<string[]>([]);
  const [splitOpen, setSplitOpen] = useState<string | null>(null);
  const [splitSel, setSplitSel] = useState<string[]>([]);
  const [notice, setNotice] = useState("");
  const faces = useRef<HTMLDivElement>(null);

  // 좁은 화면(패널이 인물 목록 아래)에서 인물을 펼치면 얼굴 격자로 내려간다.
  useEffect(() => {
    if (!splitOpen || window.matchMedia("(min-width: 1024px)").matches) return;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    faces.current?.scrollIntoView({ behavior: still ? "auto" : "smooth", block: "start" });
  }, [splitOpen]);

  /** 요청 하나를 보낸다. 409(다른 창에서 이미 상태가 바뀜)는 서버 상태를 다시 읽어 그 화면으로 보낸다. 성공하면 true. */
  const run = async (call: () => Promise<Project>, fail: (e: unknown) => { title: string; body: string }) => {
    if (busy) return false;
    setBusy(true);
    setError(null);
    try {
      onChange(await call());
      return true;
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        try {
          onChange(await getProject(project.id));
          // TracksUnavailable은 상태가 바뀐 것이 아니라 나눌 수 없는 예전 결과라 이유를 보여 준다.
          if (e.error !== "TracksUnavailable") return false;
        } catch {}
      }
      setError(fail(e));
      return false;
    } finally {
      setBusy(false);
    }
  };

  const submit = (person_ids: string[]) =>
    run(
      () => selectProtagonist(project.id, { person_ids, blur_enabled: blur, reframe_enabled: reframe }),
      () => ({ title: "주인공을 저장하지 못했어요", body: "네트워크 연결을 확인한 뒤 다시 눌러 주세요. 고른 얼굴은 그대로 남아 있어요." }),
    );

  const errorBox = error && (
    <div role="alert" className="flex flex-col gap-1 scene rounded-xl border border-danger bg-surface px-4 py-3.5 text-sm leading-[1.55]">
      <strong className="font-bold text-danger">{error.title}</strong>
      <span className="text-fg-muted">{error.body}</span>
    </div>
  );

  if (project.persons.length === 0) {
    return (
      <WorkScene className="px-5 py-14 md:px-16">
        <div className="flex max-w-[600px] flex-col items-start gap-5">
        <div aria-hidden="true" className="flex gap-2.5">
          {[0.42, 0.12, 0.06].map((a) => (
            <span key={a} className="size-14 rounded-full border-[1.5px] border-dashed border-fg-subtle" style={{ opacity: a / 0.42 }} />
          ))}
        </div>
        <h1 className="m-0 text-title-work text-ink">영상에서 얼굴을 찾지 못했어요</h1>
        <p className="m-0 text-[15px] leading-[1.6] text-fg-muted">
          고를 주인공이 없어서 바로 다음 단계로 넘어갈게요.
          {blur ? " 번호판은 자동으로 흐리지만 놓칠 수 있으니 공유 전에 확인해 주세요." : " 블러가 꺼져 있어 번호판이 그대로 보이니 공유 전에 확인해 주세요."}
        </p>
        {errorBox}
        <button
          type="button"
          aria-disabled={busy}
          onClick={() => submit([])}
          className="flex h-12 items-center rounded-[10px] bg-accent px-7 text-[15px] font-bold text-accent-ink transition-transform active:scale-[0.98]"
        >
          다음 단계로
        </button>
        </div>
      </WorkScene>
    );
  }

  // 합치거나 나누거나 되돌리면 인물 목록이 바뀐다. 묶음 대표는 목록 앞쪽 인물이라 낯선 얼굴일 수 있으므로, 바뀐 묶음에 걸린 주인공 선택은
  // merge·split·reset에서 비우고 다시 고르게 한다(낯선 얼굴이 주인공으로 남아 블러 없이 나가지 않게). 아래 repOf는 다른 창에서 목록이 바뀐 경우 없는 id를 버리는 용도다.
  const repOf = (id: string) => project.persons.find((p) => p.person_id === id || p.members.some((m) => m.person_id === id));
  const selected = [...new Set(sel.map((id) => repOf(id)?.person_id).filter((id): id is string => !!id))];
  const picked = [...new Set(mergeSel.map((id) => repOf(id)?.person_id).filter((id): id is string => !!id))];
  const flip = (list: string[], id: string) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);
  const thumb = (id: string) => project.persons.find((p) => p.person_id === id)!.thumbnail_url;
  const hasMerged = project.persons.some((p) => p.members.length > 1);
  const hasSplit = project.persons.some((p) => p.members.some((mb) => mb.split_from !== null));
  const canSplitAny = project.persons.some((p) => p.members.some((mb) => mb.tracks.length > 0));
  // 떼는 쪽과 남는 쪽 모두 얼굴 사진이 있어야 하므로, 사진 있는 트랙이 2개 이상인 구성원이 있어야 나눌 수 있다.
  const splittable = (p: Project["persons"][number]) => p.members.some((mb) => mb.tracks.filter((t) => t.thumbnail_url).length >= 2);
  const open = project.persons.find((p) => p.person_id === splitOpen) ?? null;
  const splitMember = open?.members.find((mb) => mb.tracks.some((t) => splitSel.includes(t.track_id))) ?? null;
  const cut = splitMember ? splitSel.filter((id) => splitMember.tracks.some((t) => t.track_id === id)) : [];
  const restOk = !!splitMember && splitMember.tracks.some((t) => t.thumbnail_url && !cut.includes(t.track_id));
  const canSplit = cut.length > 0 && restOk;

  const toggle = (p: Project["persons"][number], i: number) => {
    const id = p.person_id;
    // 요청이 도는 동안에는 선택을 바꾸지 않는다(성공 뒤 비울 선택이 요청 중에 다시 생기지 않게).
    if (busy) return;
    if (mode === "merge") return setMergeSel(flip(picked, id));
    if (mode === "pick") return setSel(flip(selected, id));
    if (!splittable(p)) return;
    const next = splitOpen === id ? null : id;
    setSplitOpen(next);
    setSplitSel([]);
    setError(null);
    setNotice(next ? `${label(i)}을 펼쳤어요. 다른 사람인 얼굴을 고르세요.` : "");
  };

  const switchMode = (next: "pick" | "merge" | "split") => {
    if (busy) return;
    setMode(next);
    setMergeSel([]);
    setSplitOpen(null);
    setSplitSel([]);
    setError(null);
    setNotice(
      next === "merge"
        ? "같은 사람 합치기 중이에요. 같은 사람인 얼굴을 2명 이상 고르세요. 고른 주인공은 그대로 남아 있어요."
        : next === "split"
          ? "다른 사람 떼어 내기 중이에요. 다른 사람 얼굴이 섞인 인물을 눌러 펼치세요."
          : "주인공 고르기로 돌아왔어요.",
    );
  };

  /** 한 구성원 안에서만 뗄 수 있어, 다른 구성원의 얼굴을 누르면 그 구성원으로 새로 고른다. */
  const toggleTrack = (memberId: string, trackId: string) => {
    if (busy) return;
    const same = splitMember?.person_id === memberId;
    setSplitSel(same ? flip(cut, trackId) : [trackId]);
    if (!same && splitMember) setNotice("한 번에 한 얼굴 묶음에서만 뗄 수 있어 고른 것을 바꿨어요.");
  };

  const merge = async () => {
    if (picked.length < 2) return;
    // 합칠 묶음에 걸린 주인공 선택: 합친 뒤에는 대표(낯선 얼굴일 수 있다)로 바뀌므로 비운다.
    // 판정은 요청 전 목록(repOf) 기준이고, 비우기는 성공한 시점의 선택에 한다.
    const hit = (id: string) => picked.includes(repOf(id)?.person_id ?? "");
    const touched = sel.some(hit);
    const ok = await run(
      () => mergePersons(project.id, { person_ids: picked }),
      (e) => ({ title: "인물을 합치지 못했어요", body: mergeErrorText(e) }),
    );
    if (ok) {
      setMode("pick");
      setMergeSel([]);
      setSel((s) => s.filter((id) => !hit(id)));
      setNotice(
        touched
          ? `${picked.length}명을 한 사람으로 합쳤어요. 합친 인물이 바뀌었으니 주인공을 다시 골라 주세요.`
          : `${picked.length}명을 한 사람으로 합쳤어요. 이제 주인공을 골라 주세요.`,
      );
    }
  };

  const split = async () => {
    if (!open || !canSplit) return;
    // 떼어 낸 원래 인물(묶음)에 걸린 주인공 선택: 얼굴 구성이 바뀌었으니 비운다. 새 인물은 아직 아무도 고르지 않았다.
    // 판정은 요청 전 목록(repOf) 기준이고, 비우기는 성공한 시점의 선택에 한다.
    const hit = (id: string) => repOf(id)?.person_id === open.person_id;
    const touched = sel.some(hit);
    const before = new Set(project.persons.map((p) => p.person_id));
    let after: Project | null = null;
    const ok = await run(
      async () => (after = await splitPerson(project.id, { track_ids: cut })),
      (e) => ({ title: "인물을 나누지 못했어요", body: splitErrorText(e) }),
    );
    if (ok) {
      const i = (after as Project | null)?.persons.findIndex((p) => !before.has(p.person_id)) ?? -1;
      setMode("pick");
      setSplitOpen(null);
      setSplitSel([]);
      setSel((s) => s.filter((id) => !hit(id)));
      setNotice(
        `얼굴 ${cut.length}개를 ${i >= 0 ? `${label(i)}(새 인물)` : "새 인물"}로 떼어 냈어요. ` +
          (touched ? "나눈 인물이 바뀌었으니 주인공을 다시 골라 주세요." : "이제 주인공을 골라 주세요."),
      );
    }
  };

  /** 되돌리기 버튼 이름. 안내 문구는 합치거나 나눈 뒤 보일 이름을 쓴다. */
  const resetName = (merged: boolean, splitDone: boolean) =>
    merged && splitDone ? "합치기·나누기 되돌리기" : splitDone ? "나눈 것 되돌리기" : "합친 것 되돌리기";
  const resetText = resetName(hasMerged, hasSplit);

  const reset = async () => {
    const ok = await run(
      () => resetPersons(project.id),
      () => ({ title: "처음대로 되돌리지 못했어요", body: "네트워크 연결을 확인한 뒤 다시 눌러 주세요." }),
    );
    if (ok) {
      setMode("pick");
      setMergeSel([]);
      setSplitOpen(null);
      setSplitSel([]);
      setSel([]);
      setNotice("인물을 처음 찾은 그대로 되돌렸어요. 주인공을 다시 골라 주세요.");
    }
  };

  const n = selected.length;
  const m = picked.length;
  // 고른 주인공 가운데 합친 묶음: 보내기 전에 구성원 얼굴을 모두 확인하게 한다.
  const groups = project.persons.flatMap((p, i) => (selected.includes(p.person_id) && p.members.length > 1 ? [{ p, i }] : []));
  const ready = n > 0;
  const mergeText = n === 0 ? "선택한 얼굴이 없어요" : n === 1 ? "이 사람을 주인공으로 지정해요" : `얼굴 ${n}개를 같은 인물로 합쳐 주인공 A로 지정해요`;

  return (
    <WorkScene
      className="grid grid-cols-1 items-start gap-10 px-5 pb-8 pt-7 md:gap-12 md:px-16 md:pb-[72px] md:pt-14 lg:grid-cols-[minmax(0,1fr)_368px]"
    >
      <div className="flex flex-col gap-8">
        <div className="flex flex-col gap-3.5">
          <h1 className="m-0 text-title-work text-ink">
            주인공을 골라 주세요
          </h1>
          <p className="m-0 max-w-[620px] text-base leading-[1.6] text-fg-muted [text-wrap:pretty]">
            AI가 영상에서 {project.persons.length}명을 찾았어요. 같은 사람이 각도나 조명 때문에 따로 잡혔다면 ‘같은 사람 합치기’로 먼저 한
            사람으로 묶어 주세요.
          </p>
        </div>
        <div className="flex flex-col gap-2.5">
          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              aria-pressed={mode === "merge"}
              aria-disabled={busy || undefined}
              onClick={() => switchMode(mode === "merge" ? "pick" : "merge")}
              className={`flex h-11 items-center gap-2 rounded-[10px] border px-4 text-sm font-semibold transition-colors ${
                mode === "merge" ? "border-accent bg-accent-soft text-accent-text" : "border-line-strong bg-surface text-fg [@media(hover:hover)]:hover:bg-raised"
              }`}
            >
              <span aria-hidden="true" className="flex">
                <span className="size-3.5 rounded-full border-[1.5px] border-current" />
                <span className="-ml-1.5 size-3.5 rounded-full border-[1.5px] border-current bg-current/20" />
              </span>
              같은 사람 합치기
            </button>
            {canSplitAny && (
              <button
                type="button"
                aria-pressed={mode === "split"}
                aria-disabled={busy || undefined}
                onClick={() => switchMode(mode === "split" ? "pick" : "split")}
                className={`flex h-11 items-center gap-2 rounded-[10px] border px-4 text-sm font-semibold transition-colors ${
                  mode === "split" ? "border-accent bg-accent-soft text-accent-text" : "border-line-strong bg-surface text-fg [@media(hover:hover)]:hover:bg-raised"
                }`}
              >
                <span aria-hidden="true" className="flex gap-1">
                  <span className="size-3.5 rounded-full border-[1.5px] border-current" />
                  <span className="size-3.5 rounded-full border-[1.5px] border-dashed border-current" />
                </span>
                다른 사람 떼어 내기
              </button>
            )}
            {(hasMerged || hasSplit) && (
              <button
                type="button"
                aria-disabled={busy}
                onClick={reset}
                className="h-11 rounded-[10px] px-3 text-sm text-fg-muted underline underline-offset-[3px] [@media(hover:hover)]:hover:text-fg"
              >
                {resetText}
              </button>
            )}
          </div>
          <p role="status" className="m-0 text-sm leading-[1.5] text-fg-muted empty:hidden">
            {notice}
          </p>
        </div>
        <div className="panel grid grid-cols-[repeat(auto-fill,minmax(120px,1fr))] gap-x-4 gap-y-5 rounded-2xl p-3 md:p-5">
          {project.persons.map((p, i) => {
            const on = mode === "split" ? splitOpen === p.person_id : (mode === "merge" ? picked : selected).includes(p.person_id);
            const many = p.members.length > 1;
            const madeBySplit = p.members.some((mb) => mb.split_from !== null);
            const off = mode === "split" && !splittable(p);
            const k = mode === "split" ? (splitOpen ? 1 : 0) : mode === "merge" ? m : n;
            return (
              <button
                type="button"
                key={p.person_id}
                aria-pressed={mode === "split" ? undefined : on}
                aria-expanded={mode === "split" && !off ? on : undefined}
                aria-disabled={off || busy || undefined}
                aria-label={
                  [label(i), many && `${p.members.length}명을 합친 인물`, madeBySplit && "나눠 만든 인물", off && "나눌 얼굴이 부족해요"]
                    .filter(Boolean)
                    .join(", ")
                }
                onClick={() => toggle(p, i)}
                className={`flex flex-col items-center gap-2.5 rounded-md p-3 transition-colors ${off ? "cursor-not-allowed" : "cursor-pointer [@media(hover:hover)]:hover:bg-raised"}`}
              >
                <span
                  className={`relative block aspect-square w-full overflow-hidden rounded-full bg-media ${on ? "ring-[3px] ring-accent-text ring-offset-[3px] ring-offset-surface" : ""}`}
                  style={{ opacity: off ? 0.4 : k && !on ? 0.72 : 1 }}
                >
                  <img src={p.thumbnail_url} alt="" loading="lazy" className="absolute inset-0 size-full object-cover" />
                  {on && (
                    <span
                      aria-hidden="true"
                      className="absolute bottom-1 right-1 grid size-[26px] place-items-center rounded-full bg-accent text-[13px] font-bold text-accent-ink"
                    >
                      ✓
                    </span>
                  )}
                </span>
                <span className={`whitespace-nowrap text-sm font-semibold ${on ? "text-fg" : "text-fg-muted"}`}>{label(i)}</span>
                {on && (
                  <span aria-hidden="true" className="-mt-1.5 text-[13px] font-semibold text-accent-text">
                    {mode === "split" ? "펼친 인물" : mode === "merge" ? "합칠 얼굴" : n > 1 ? "→ A" : "주인공"}
                  </span>
                )}
                {madeBySplit && (
                  <span aria-hidden="true" className="-mt-1 text-xs font-semibold text-fg-muted">
                    나눠 만든 인물
                  </span>
                )}
                {many && (
                  <span className="flex flex-col items-center gap-1.5">
                    <span aria-hidden="true" className="flex flex-wrap justify-center pl-2">
                      {p.members.map((mb) => (
                        <img
                          key={mb.person_id}
                          src={mb.thumbnail_url}
                          alt=""
                          loading="lazy"
                          className="-ml-2 size-7 max-w-none rounded-full border-2 border-surface bg-media object-cover"
                        />
                      ))}
                    </span>
                    <span aria-hidden="true" className="text-xs font-semibold text-fg-muted">
                      {p.members.length}명을 합쳤어요
                    </span>
                  </span>
                )}
              </button>
            );
          })}
        </div>
      </div>

      {mode === "split" ? (
        <div ref={faces} className="panel flex scroll-mt-24 flex-col gap-5 rounded-2xl p-6 lg:sticky lg:top-24">
          <div className="flex items-baseline justify-between">
            <strong className="text-[17px] font-bold">다른 사람 떼어 내기</strong>
            <button type="button" onClick={() => setSplitSel([])} className="h-11 text-[13px] text-fg-muted underline underline-offset-[3px]">
              선택 해제
            </button>
          </div>
          <div className="flex min-h-[72px] flex-col justify-center gap-3.5 rounded-xl bg-sunken p-5">
            {!open ? (
              <div className="flex items-center gap-3.5">
                <span aria-hidden="true" className="size-14 flex-none rounded-full border-[1.5px] border-dashed border-line-strong" />
                <span className="text-sm text-fg-muted">다른 사람 얼굴이 섞인 인물을 눌러 펼치세요</span>
              </div>
            ) : (
              <>
                <span className="text-[13px] font-semibold text-fg">{label(project.persons.indexOf(open))}에서 찾은 얼굴</span>
                {open.members.map((mb, j) => (
                  <div key={mb.person_id} role="group" aria-label={open.members.length > 1 ? `합친 얼굴 묶음 ${j + 1}` : "얼굴 장면"} className="flex flex-col gap-2">
                    {open.members.length > 1 && <span className="text-xs font-semibold text-fg-muted">합친 얼굴 묶음 {j + 1}</span>}
                    <div className="grid grid-cols-[repeat(auto-fill,minmax(64px,1fr))] gap-2">
                      {mb.tracks.map((t, ti) =>
                        t.thumbnail_url ? (
                          <button
                            type="button"
                            key={t.track_id}
                            aria-pressed={cut.includes(t.track_id)}
                            aria-label={`얼굴 장면 ${ti + 1}`}
                            onClick={() => toggleTrack(mb.person_id, t.track_id)}
                            className={`relative aspect-square min-h-11 overflow-hidden rounded-lg bg-media ${
                              cut.includes(t.track_id) ? "ring-[3px] ring-accent-text ring-offset-2 ring-offset-sunken" : ""
                            }`}
                          >
                            <img src={t.thumbnail_url} alt="" loading="lazy" className="absolute inset-0 size-full object-cover" />
                            {cut.includes(t.track_id) && (
                              <span aria-hidden="true" className="absolute bottom-1 right-1 grid size-[22px] place-items-center rounded-full bg-accent text-xs font-bold text-accent-ink">
                                ✓
                              </span>
                            )}
                          </button>
                        ) : (
                          <span
                            key={t.track_id}
                            className="grid aspect-square min-h-11 place-items-center rounded-lg border-[1.5px] border-dashed border-line-strong p-1 text-center text-[11px] leading-tight text-fg-subtle"
                          >
                            얼굴 사진 없음
                          </span>
                        ),
                      )}
                    </div>
                  </div>
                ))}
              </>
            )}
            {open && (
              <span className="text-sm leading-[1.5] text-fg">
                {cut.length === 0
                  ? "다른 사람인 얼굴을 눌러 고르세요"
                  : restOk
                    ? `얼굴 ${cut.length}개를 새 인물로 떼어 내요`
                    : "얼굴을 모두 떼어 낼 수는 없어요. 사진 있는 얼굴을 하나 이상 남겨 주세요."}
              </span>
            )}
          </div>
          <p className="m-0 text-[13px] leading-[1.55] text-fg-muted">
            한 인물에 다른 사람 얼굴이 섞였을 때 그 얼굴만 떼어 새 인물로 만들어요. 떼어 낸 얼굴은 주인공으로 고르지 않으면 블러돼요. 잘못
            나눴다면 ‘{resetName(hasMerged, true)}’로 처음대로 돌릴 수 있어요.
          </p>
          {errorBox}
          <div className="flex flex-col gap-2.5">
            <button
              type="button"
              aria-disabled={!canSplit || busy}
              onClick={split}
              className={`flex h-12 items-center justify-center rounded-[10px] text-base font-bold transition-transform active:scale-[0.98] ${canSplit ? "bg-accent text-accent-ink" : "bg-raised text-fg-muted"}`}
            >
              새 인물로 떼어 내기
            </button>
            <button type="button" onClick={() => switchMode("pick")} className="h-11 rounded-[10px] text-sm font-semibold text-fg-muted [@media(hover:hover)]:hover:text-fg">
              나누지 않고 주인공 고르기로 돌아가기
            </button>
          </div>
        </div>
      ) : mode === "merge" ? (
        <div className="panel flex flex-col gap-5 rounded-2xl p-6 lg:sticky lg:top-24">
          <div className="flex items-baseline justify-between">
            <strong className="text-[17px] font-bold">같은 사람 합치기</strong>
            <button type="button" onClick={() => setMergeSel([])} className="text-[13px] text-fg-muted underline underline-offset-[3px]">
              선택 해제
            </button>
          </div>
          <div className="flex min-h-[72px] flex-col justify-center gap-3.5 rounded-xl bg-sunken p-5">
            {m === 0 ? (
              <div className="flex items-center gap-3.5">
                <span aria-hidden="true" className="size-14 rounded-full border-[1.5px] border-dashed border-line-strong" />
                <span className="text-sm text-fg-muted">같은 사람인 얼굴을 눌러 고르세요</span>
              </div>
            ) : (
              <div aria-hidden="true" className="flex flex-wrap pl-4">
                {picked.map((id) => (
                  <img key={id} src={thumb(id)} alt="" className="-ml-4 size-[52px] max-w-none rounded-full border-[3px] border-surface bg-media object-cover" />
                ))}
              </div>
            )}
            <span className="text-sm leading-[1.5] text-fg">
              {m < 2 ? "2명 이상 골라야 합칠 수 있어요" : `얼굴 ${m}개를 한 사람으로 합쳐요`}
            </span>
          </div>
          <p className="m-0 text-[13px] leading-[1.55] text-fg-muted">
            다른 사람을 합치면 그 얼굴도 주인공이 되어 블러되지 않아요. 합치기 전에 얼굴을 한 번 더 확인하세요. 잘못 합쳤다면 ‘{resetName(true, hasSplit)}’로 처음대로
            돌릴 수 있어요.
          </p>
          {errorBox}
          <div className="flex flex-col gap-2.5">
            <button
              type="button"
              aria-disabled={m < 2 || busy}
              onClick={merge}
              className={`flex h-12 items-center justify-center rounded-[10px] text-base font-bold transition-transform active:scale-[0.98] ${m >= 2 ? "bg-accent text-accent-ink" : "bg-raised text-fg-muted"}`}
            >
              한 사람으로 합치기
            </button>
            <button type="button" onClick={() => switchMode("pick")} className="h-11 rounded-[10px] text-sm font-semibold text-fg-muted [@media(hover:hover)]:hover:text-fg">
              합치지 않고 주인공 고르기로 돌아가기
            </button>
          </div>
        </div>
      ) : (
        <div className="panel flex flex-col gap-5 rounded-2xl p-6 lg:sticky lg:top-24">
          <div className="flex items-baseline justify-between">
            <strong className="text-[17px] font-bold">주인공</strong>
            <button type="button" onClick={() => setSel([])} className="text-[13px] text-fg-muted underline underline-offset-[3px]">
              선택 해제
            </button>
          </div>

          <div className="flex min-h-[72px] flex-col justify-center gap-3.5 rounded-xl bg-sunken p-5">
            {n === 0 ? (
              <div className="flex items-center gap-3.5">
                <span aria-hidden="true" className="size-14 rounded-full border-[1.5px] border-dashed border-line-strong" />
                <span className="text-sm text-fg-muted">왼쪽에서 얼굴을 눌러 고르세요</span>
              </div>
            ) : (
              <div aria-hidden="true" className="flex items-center gap-3.5">
                <div className="flex pl-4">
                  {selected.map((id) => (
                    <img key={id} src={thumb(id)} alt="" className="-ml-4 size-[52px] max-w-none rounded-full border-[3px] border-surface bg-media object-cover" />
                  ))}
                </div>
                {n > 1 && (
                  <>
                    <span className="text-xl text-fg-muted">→</span>
                    <span className="relative grid size-[60px] place-items-center overflow-hidden rounded-full bg-surface ring-[3px] ring-accent-text ring-offset-[3px] ring-offset-surface">
                      <img src={thumb(selected[0])} alt="" className="absolute inset-0 size-full object-cover opacity-50" />
                      <span className="relative font-head text-xl font-bold">A</span>
                    </span>
                  </>
                )}
              </div>
            )}
            <span className="text-sm leading-[1.5] text-fg">{mergeText}</span>
            {groups.map(({ p, i }) => (
              <div key={p.person_id} className="flex flex-col gap-1.5 border-t border-line pt-3">
                <span className="text-[13px] font-semibold text-fg">
                  {label(i)} · {p.members.length}명을 합친 인물
                </span>
                <span className="flex flex-wrap pl-2">
                  {p.members.map((mb, j) => (
                    <img
                      key={mb.person_id}
                      src={mb.thumbnail_url}
                      alt={`${label(i)}에 합친 얼굴 ${j + 1}`}
                      className="-ml-2 size-9 max-w-none rounded-full border-2 border-surface bg-media object-cover"
                    />
                  ))}
                </span>
                <span className="text-[13px] leading-[1.5] text-fg-muted">이 얼굴들은 모두 블러되지 않아요. 다른 사람이 섞였다면 ‘{resetText}’로 되돌려 주세요.</span>
              </div>
            ))}
          </div>

          <div className="flex flex-col gap-2.5 border-t border-line pt-1">
            <div className="flex items-center justify-between pt-4">
              <div className="flex flex-col gap-0.5">
                <span className="text-[15px] font-semibold">얼굴 블러</span>
                <span className="text-[13px] text-fg-subtle">{blur ? "켜짐" : "꺼짐"}</span>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={blur}
                aria-label="얼굴 블러"
                onClick={() => setBlur((b) => !b)}
                className={`relative box-border h-7 w-12 flex-none rounded-full transition-[background] duration-200 ${blur ? "bg-accent" : "bg-off"}`}
              >
                <span className={`absolute top-1 size-5 rounded-full bg-white transition-[left] duration-200 ${blur ? "left-[24px]" : "left-1"}`} />
              </button>
            </div>
            <span className={`text-[13px] leading-[1.55] ${blur ? "text-fg-muted" : "text-danger"}`}>
              {blur
                ? "주인공이 아닌 얼굴은 모두 블러되고 번호판도 자동으로 흐려요. 번호판은 놓칠 수 있으니 결과를 확인해 주세요."
                : "블러를 끄면 모든 얼굴이 그대로 보여요. 공유 전에 꼭 확인하세요."}
            </span>
          </div>

          <div className={`flex flex-col gap-2.5 border-t border-line pt-1 ${ready ? "" : "opacity-50"}`}>
            <div className="flex items-center justify-between pt-4">
              <div className="flex flex-col gap-0.5">
                <span className="text-[15px] font-semibold">주인공 따라 꽉 차게 자르기</span>
                <span className="text-[13px] text-fg-subtle">{reframe ? "켜짐" : "꺼짐"}</span>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={reframe}
                aria-disabled={!ready}
                aria-label="주인공 따라 꽉 차게 자르기"
                onClick={() => ready && setReframe((r) => !r)}
                className={`relative box-border h-7 w-12 flex-none rounded-full transition-[background] duration-200 ${reframe ? "bg-accent" : "bg-off"}`}
              >
                <span className={`absolute top-1 size-5 rounded-full bg-white transition-[left] duration-200 ${reframe ? "left-[24px]" : "left-1"}`} />
              </button>
            </div>
            <span className="text-[13px] leading-[1.55] text-fg-muted">
              {!ready
                ? "주인공을 고르면 쓸 수 있어요."
                : reframe
                  ? "가로 영상은 주인공 얼굴을 따라 세로 화면을 꽉 채워요. 여러 사람이 나오는 장면은 지금처럼 통째로 보여 줘요."
                  : "가로 영상을 자르지 않고 흐린 배경 위에 통째로 보여 줘요."}
            </span>
          </div>

          {errorBox}
          <button
            type="button"
            aria-disabled={!ready || busy}
            onClick={() => ready && submit(selected)}
            className={`flex h-12 items-center justify-center rounded-[10px] text-base font-bold transition-transform active:scale-[0.98] ${ready ? "bg-accent text-accent-ink" : "bg-raised text-fg-muted"}`}
          >
            {!ready ? "주인공을 한 명 이상 골라 주세요" : project.media_kind === "speech" ? "다음 · 자막 검토" : "다음 · 숏폼 만들기"}
          </button>
        </div>
      )}
    </WorkScene>
  );
}

function mergeErrorText(e: unknown): string {
  if (e instanceof ApiError && e.status === 422) {
    if (e.error === "TooManyMergedPersons") return "한 사람으로 합칠 수 있는 건 20명까지예요.";
    if (e.error === "UnknownPerson") return "찾을 수 없는 인물이 있어요. 화면을 새로고침한 뒤 다시 골라 주세요.";
    return "서로 다른 인물을 2명 이상 골라 주세요.";
  }
  return "네트워크 연결을 확인한 뒤 다시 눌러 주세요. 고른 얼굴은 그대로 남아 있어요.";
}

function splitErrorText(e: unknown): string {
  if (e instanceof ApiError && e.status === 409 && e.error === "TracksUnavailable") return "예전에 분석한 영상이라 인물을 나눌 수 없어요.";
  if (e instanceof ApiError && e.status === 422) {
    if (e.error === "UnknownTrack") return "찾을 수 없는 얼굴이 있어요. 화면을 새로고침한 뒤 다시 골라 주세요.";
    return "고른 얼굴로는 나눌 수 없어요. 다시 골라 주세요.";
  }
  return "네트워크 연결을 확인한 뒤 다시 눌러 주세요. 고른 얼굴은 그대로 남아 있어요.";
}
