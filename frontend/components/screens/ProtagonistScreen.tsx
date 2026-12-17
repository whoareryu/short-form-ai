"use client";

import { useState } from "react";
import type { ScreenProps } from "@/components/screens/types";
import { WorkScene } from "@/components/WorkScene";
import { ApiError } from "@/lib/api";
import type { Project } from "@/contracts/editing";
import { getProject, mergePersons, resetPersons, selectProtagonist } from "@/lib/editing";

const label = (i: number) => `인물 ${String(i + 1).padStart(2, "0")}`;

/**
 * 3a/3b: awaiting_protagonist. 여러 명을 고르면 같은 인물로 합친다.
 * 백엔드가 인물별 등장 시간을 주지 않아 시안의 "4:12" 줄(과 aria-label의 "등장 4:12")은 뺐다.
 * 3c 로딩 스켈레톤은 따로 두지 않고, 썸네일이 오기 전까지 타일 배경(surface)이 스켈레톤 역할을 한다.
 * "같은 사람 합치기" 모드는 주인공 선택과 따로 고른다(mergeSel). 합친 묶음은 카드에 구성원 썸네일을 모두 보여
 * 잘못 합친 낯선 얼굴(주인공이 되면 블러되지 않는다)을 알아보게 한다.
 */
export function ProtagonistScreen({ project, onChange }: ScreenProps) {
  const [sel, setSel] = useState<string[]>([]);
  const [blur, setBlur] = useState(project.blur_enabled);
  const [reframe, setReframe] = useState(project.reframe_enabled);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ title: string; body: string } | null>(null);
  const [mergeMode, setMergeMode] = useState(false);
  const [mergeSel, setMergeSel] = useState<string[]>([]);
  const [notice, setNotice] = useState("");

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
          return false;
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
    <div role="alert" className="flex flex-col gap-1 scene rounded-xl border border-danger bg-white px-4 py-3.5 text-sm leading-[1.55]">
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

  // 합치거나 되돌리면 인물 목록이 바뀐다. 묶음 대표는 목록 앞쪽 인물이라 낯선 얼굴일 수 있으므로, 바뀐 묶음에 걸린 주인공 선택은
  // merge·reset에서 비우고 다시 고르게 한다. 아래 repOf는 다른 창에서 목록이 바뀐 경우 없는 id를 버리는 용도다.
  const repOf = (id: string) => project.persons.find((p) => p.person_id === id || p.members.some((m) => m.person_id === id));
  const selected = [...new Set(sel.map((id) => repOf(id)?.person_id).filter((id): id is string => !!id))];
  const picked = [...new Set(mergeSel.map((id) => repOf(id)?.person_id).filter((id): id is string => !!id))];
  const flip = (list: string[], id: string) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);
  const toggle = (id: string) => (mergeMode ? setMergeSel(flip(picked, id)) : setSel(flip(selected, id)));
  const thumb = (id: string) => project.persons.find((p) => p.person_id === id)!.thumbnail_url;
  const hasMerged = project.persons.some((p) => p.members.length > 1);

  const switchMode = () => {
    const next = !mergeMode;
    setMergeMode(next);
    setMergeSel([]);
    setError(null);
    setNotice(
      next
        ? "같은 사람 합치기 중이에요. 같은 사람인 얼굴을 2명 이상 고르세요. 고른 주인공은 그대로 남아 있어요."
        : "주인공 고르기로 돌아왔어요.",
    );
  };

  const merge = async () => {
    if (picked.length < 2) return;
    // 합칠 묶음에 걸린 주인공 선택: 합친 뒤에는 대표(낯선 얼굴일 수 있다)로 바뀌므로 비운다.
    const touched = sel.filter((id) => picked.includes(repOf(id)?.person_id ?? ""));
    const ok = await run(
      () => mergePersons(project.id, { person_ids: picked }),
      (e) => ({ title: "인물을 합치지 못했어요", body: mergeErrorText(e) }),
    );
    if (ok) {
      setMergeMode(false);
      setMergeSel([]);
      setSel((s) => s.filter((id) => !touched.includes(id)));
      setNotice(
        touched.length
          ? `${picked.length}명을 한 사람으로 합쳤어요. 합친 인물이 바뀌었으니 주인공을 다시 골라 주세요.`
          : `${picked.length}명을 한 사람으로 합쳤어요. 이제 주인공을 골라 주세요.`,
      );
    }
  };

  const reset = async () => {
    const ok = await run(
      () => resetPersons(project.id),
      () => ({ title: "합친 것을 되돌리지 못했어요", body: "네트워크 연결을 확인한 뒤 다시 눌러 주세요." }),
    );
    if (ok) {
      setMergeSel([]);
      setSel([]);
      setNotice("합친 인물을 처음 찾은 그대로 되돌렸어요. 주인공을 다시 골라 주세요.");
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
              aria-pressed={mergeMode}
              onClick={switchMode}
              className={`flex h-10 items-center gap-2 rounded-[10px] border px-4 text-sm font-semibold transition-colors ${
                mergeMode ? "border-accent bg-accent-soft text-accent-text" : "border-line-strong bg-white text-fg [@media(hover:hover)]:hover:bg-raised"
              }`}
            >
              <span aria-hidden="true" className="flex">
                <span className="size-3.5 rounded-full border-[1.5px] border-current" />
                <span className="-ml-1.5 size-3.5 rounded-full border-[1.5px] border-current bg-current/20" />
              </span>
              같은 사람 합치기
            </button>
            {hasMerged && (
              <button
                type="button"
                aria-disabled={busy}
                onClick={reset}
                className="h-10 rounded-[10px] px-3 text-sm text-fg-muted underline underline-offset-[3px] [@media(hover:hover)]:hover:text-fg"
              >
                합친 것 되돌리기
              </button>
            )}
          </div>
          <p role="status" className="m-0 text-sm leading-[1.5] text-fg-muted empty:hidden">
            {notice}
          </p>
        </div>
        <div className="panel grid grid-cols-[repeat(auto-fill,minmax(120px,1fr))] gap-x-4 gap-y-5 rounded-2xl p-3 md:p-5">
          {project.persons.map((p, i) => {
            const on = (mergeMode ? picked : selected).includes(p.person_id);
            const many = p.members.length > 1;
            const k = mergeMode ? m : n;
            return (
              <button
                type="button"
                key={p.person_id}
                aria-pressed={on}
                aria-label={many ? `${label(i)}, ${p.members.length}명을 합친 인물` : label(i)}
                onClick={() => toggle(p.person_id)}
                className="flex cursor-pointer flex-col items-center gap-2.5 rounded-md p-3 transition-colors [@media(hover:hover)]:hover:bg-raised"
              >
                <span
                  className={`relative block aspect-square w-full overflow-hidden rounded-full bg-media ${on ? "ring-[3px] ring-accent-text ring-offset-[3px] ring-offset-white" : ""}`}
                  style={{ opacity: k && !on ? 0.72 : 1 }}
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
                    {mergeMode ? "합칠 얼굴" : n > 1 ? "→ A" : "주인공"}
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
                          className="-ml-2 size-7 max-w-none rounded-full border-2 border-white bg-media object-cover"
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

      {mergeMode ? (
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
                  <img key={id} src={thumb(id)} alt="" className="-ml-4 size-[52px] max-w-none rounded-full border-[3px] border-white bg-media object-cover" />
                ))}
              </div>
            )}
            <span className="text-sm leading-[1.5] text-fg">
              {m < 2 ? "2명 이상 골라야 합칠 수 있어요" : `얼굴 ${m}개를 한 사람으로 합쳐요`}
            </span>
          </div>
          <p className="m-0 text-[13px] leading-[1.55] text-fg-muted">
            다른 사람을 합치면 그 얼굴도 주인공이 되어 블러되지 않아요. 합치기 전에 얼굴을 한 번 더 확인하세요. 잘못 합쳤다면 ‘합친 것
            되돌리기’로 처음대로 돌릴 수 있어요.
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
            <button type="button" onClick={switchMode} className="h-10 rounded-[10px] text-sm font-semibold text-fg-muted [@media(hover:hover)]:hover:text-fg">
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
                    <img key={id} src={thumb(id)} alt="" className="-ml-4 size-[52px] max-w-none rounded-full border-[3px] border-white bg-media object-cover" />
                  ))}
                </div>
                {n > 1 && (
                  <>
                    <span className="text-xl text-fg-muted">→</span>
                    <span className="relative grid size-[60px] place-items-center overflow-hidden rounded-full bg-white ring-[3px] ring-accent-text ring-offset-[3px] ring-offset-white">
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
                      className="-ml-2 size-9 max-w-none rounded-full border-2 border-white bg-media object-cover"
                    />
                  ))}
                </span>
                <span className="text-[13px] leading-[1.5] text-fg-muted">이 얼굴들은 모두 블러되지 않아요. 다른 사람이 섞였다면 합친 것을 되돌려 주세요.</span>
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
