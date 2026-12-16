"use client";

import { useState } from "react";
import type { ScreenProps } from "@/components/screens/types";
import { WorkScene } from "@/components/WorkScene";
import { ApiError } from "@/lib/api";
import { getProject, selectProtagonist } from "@/lib/editing";

const label = (i: number) => `인물 ${String(i + 1).padStart(2, "0")}`;

/**
 * 3a/3b: awaiting_protagonist. 여러 명을 고르면 같은 인물로 합친다.
 * 백엔드가 인물별 등장 시간을 주지 않아 시안의 "4:12" 줄(과 aria-label의 "등장 4:12")은 뺐다.
 * 3c 로딩 스켈레톤은 따로 두지 않고, 썸네일이 오기 전까지 타일 배경(surface)이 스켈레톤 역할을 한다.
 */
export function ProtagonistScreen({ project, onChange }: ScreenProps) {
  const [sel, setSel] = useState<string[]>([]);
  const [blur, setBlur] = useState(project.blur_enabled);
  const [reframe, setReframe] = useState(project.reframe_enabled);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);

  const submit = async (person_ids: string[]) => {
    if (busy) return;
    setBusy(true);
    setError(false);
    try {
      onChange(await selectProtagonist(project.id, { person_ids, blur_enabled: blur, reframe_enabled: reframe }));
    } catch (e) {
      // 409: 다른 창에서 이미 넘어간 상태. 서버 상태를 다시 읽어 그 화면으로 보낸다.
      if (e instanceof ApiError && e.status === 409) {
        try {
          onChange(await getProject(project.id));
          return;
        } catch {}
      }
      setError(true);
    } finally {
      setBusy(false);
    }
  };

  const errorBox = error && (
    <div role="alert" className="flex flex-col gap-1 rounded-md border border-danger bg-white/80 px-4 py-3.5 text-sm leading-[1.55]">
      <strong className="font-bold text-danger">주인공을 저장하지 못했어요</strong>
      <span className="text-fg-muted">네트워크 연결을 확인한 뒤 다시 눌러 주세요. 고른 얼굴은 그대로 남아 있어요.</span>
    </div>
  );

  if (project.persons.length === 0) {
    return (
      <WorkScene tone="teal" className="px-5 py-14 md:px-16">
        <div className="flex max-w-[600px] flex-col items-start gap-5">
        <div aria-hidden="true" className="flex gap-2.5">
          {[0.42, 0.12, 0.06].map((a) => (
            <span key={a} className="size-14 rounded-full border-[1.5px] border-dashed border-teal-ink" style={{ opacity: a / 0.42 }} />
          ))}
        </div>
        <h1 className="mega m-0 text-[clamp(32px,4vw,48px)] leading-[1.06] text-ink">영상에서 얼굴을 찾지 못했어요</h1>
        <p className="m-0 text-[15px] leading-[1.6] text-fg-muted">
          고를 주인공이 없어서 블러 없이 다음 단계로 넘어갈게요. 번호판은 가려지지 않으니 공유 전에 확인해 주세요.
        </p>
        {errorBox}
        <button
          type="button"
          aria-disabled={busy}
          onClick={() => submit([])}
          className="flex h-12 items-center rounded-md bg-accent px-7 text-[15px] font-bold text-accent-ink transition-transform active:scale-[0.98]"
        >
          다음 단계로
        </button>
        </div>
      </WorkScene>
    );
  }

  const toggle = (id: string) => setSel((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));
  const thumb = (id: string) => project.persons.find((p) => p.person_id === id)!.thumbnail_url;
  const n = sel.length;
  const ready = n > 0;
  const mergeText = n === 0 ? "선택한 얼굴이 없어요" : n === 1 ? "이 사람을 주인공으로 지정해요" : `얼굴 ${n}개를 같은 인물로 합쳐 주인공 A로 지정해요`;

  return (
    <WorkScene
      tone="teal"
      className="grid grid-cols-1 items-start gap-10 px-5 pb-8 pt-7 md:gap-12 md:px-16 md:pb-[72px] md:pt-14 lg:grid-cols-[minmax(0,1fr)_368px]"
    >
      <div className="flex flex-col gap-8">
        <div className="flex flex-col gap-3.5">
          <h1 className="mega m-0 text-[clamp(36px,4.6vw,60px)] leading-[1.04] text-ink">
            <span className="text-teal-ink">주인공을</span> 골라 주세요
          </h1>
          <p className="m-0 max-w-[620px] text-base leading-[1.6] text-fg-muted [text-wrap:pretty]">
            AI가 영상에서 {project.persons.length}명을 찾았어요. 같은 사람이 각도나 조명 때문에 따로 잡혔다면 모두 선택하세요. 선택한 얼굴은 한
            사람으로 합쳐집니다.
          </p>
        </div>
        <div className="glass grid grid-cols-[repeat(auto-fill,minmax(120px,1fr))] gap-x-4 gap-y-5 rounded-[12px] p-3 md:p-5">
          {project.persons.map((p, i) => {
            const on = sel.includes(p.person_id);
            return (
              <button
                type="button"
                key={p.person_id}
                aria-pressed={on}
                aria-label={label(i)}
                onClick={() => toggle(p.person_id)}
                className="flex cursor-pointer flex-col items-center gap-2.5 rounded-md p-3 transition-colors hover:bg-white/70"
              >
                <span
                  className={`relative block aspect-square w-full overflow-hidden rounded-full bg-media ${on ? "ring-[3px] ring-teal ring-offset-[3px] ring-offset-white" : ""}`}
                  style={{ opacity: n && !on ? 0.72 : 1 }}
                >
                  <img src={p.thumbnail_url} alt="" loading="lazy" className="absolute inset-0 size-full object-cover" />
                  {on && (
                    <span
                      aria-hidden="true"
                      className="absolute bottom-1 right-1 grid size-[26px] place-items-center rounded-full bg-teal text-[13px] font-bold text-white"
                    >
                      ✓
                    </span>
                  )}
                </span>
                <span className={`whitespace-nowrap text-sm font-semibold ${on ? "text-fg" : "text-fg-muted"}`}>{label(i)}</span>
                {on && (
                  <span aria-hidden="true" className="-mt-1.5 text-[11px] font-semibold text-teal-ink">
                    {n > 1 ? "→ A" : "주인공"}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      </div>

      <div className="glass flex flex-col gap-5 rounded-[12px] p-6 lg:sticky lg:top-24">
        <div className="flex items-baseline justify-between">
          <strong className="text-[17px] font-bold">주인공</strong>
          <button type="button" onClick={() => setSel([])} className="text-[13px] text-fg-muted underline underline-offset-[3px]">
            선택 해제
          </button>
        </div>

        <div className="flex min-h-[72px] flex-col justify-center gap-3.5 rounded-md bg-[color-mix(in_srgb,var(--color-teal-fog)_16%,white)] p-5">
          {n === 0 ? (
            <div className="flex items-center gap-3.5">
              <span aria-hidden="true" className="size-14 rounded-full border-[1.5px] border-dashed border-teal-ink" />
              <span className="text-sm text-fg-muted">왼쪽에서 얼굴을 눌러 고르세요</span>
            </div>
          ) : (
            <div aria-hidden="true" className="flex items-center gap-3.5">
              <div className="flex pl-4">
                {sel.map((id) => (
                  <img key={id} src={thumb(id)} alt="" className="-ml-4 size-[52px] rounded-full border-[3px] border-white bg-media object-cover" />
                ))}
              </div>
              {n > 1 && (
                <>
                  <span className="text-xl text-fg-subtle">→</span>
                  <span className="relative grid size-[60px] place-items-center overflow-hidden rounded-full bg-white ring-[3px] ring-teal ring-offset-[3px] ring-offset-white">
                    <img src={thumb(sel[0])} alt="" className="absolute inset-0 size-full object-cover opacity-50" />
                    <span className="relative font-head text-xl font-bold">A</span>
                  </span>
                </>
              )}
            </div>
          )}
          <span className="text-sm leading-[1.5] text-fg">{mergeText}</span>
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
              className={`relative box-border h-7 w-12 flex-none rounded-full transition-[background] duration-200 ${blur ? "bg-teal" : "bg-off"}`}
            >
              <span className={`absolute top-1 size-5 rounded-full bg-white transition-[left] duration-200 ${blur ? "left-[24px]" : "left-1"}`} />
            </button>
          </div>
          <span className={`text-[13px] leading-[1.55] ${blur ? "text-fg-muted" : "text-danger"}`}>
            {blur
              ? "주인공이 아닌 얼굴은 모두 블러됩니다. 번호판은 가려지지 않아요."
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
              className={`relative box-border h-7 w-12 flex-none rounded-full transition-[background] duration-200 ${reframe ? "bg-teal" : "bg-off"}`}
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
          onClick={() => ready && submit(sel)}
          className={`flex h-12 items-center justify-center rounded-md text-base font-bold transition-transform active:scale-[0.98] ${ready ? "bg-accent text-accent-ink" : "bg-raised text-fg-subtle"}`}
        >
          {!ready ? "주인공을 한 명 이상 골라 주세요" : project.media_kind === "speech" ? "다음 · 자막 검토" : "다음 · 숏폼 만들기"}
        </button>
      </div>
    </WorkScene>
  );
}
