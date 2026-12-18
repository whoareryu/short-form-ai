"use client";

import { type KeyboardEvent, useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { Short } from "@/contracts/editing";

const BLUR_CHECKS = ["주인공이 아닌 얼굴이 모두 가려진 걸 확인했어요", "번호판이 가려졌는지, 그 밖에 보이면 안 되는 정보가 없는지 확인했어요"];
// 블러를 껐으면 가려졌다는 문장에 동의시키지 않는다
const NO_BLUR_CHECKS = ["블러 없이 모든 얼굴과 번호판이 보인다는 걸 알고 있어요", "다른 사람에게 보여도 괜찮은 영상인지 확인했어요"];
const FOCUSABLE = "button:not([disabled]), input";

type Props = {
  /** 블러 결과를 살펴볼 미리보기. 앞의 3개만 첫 장면으로 보여 준다. */
  shorts: Short[];
  /** 주인공 화면에서 고른 블러 여부. 끄면 확인 문구가 바뀐다. */
  blurEnabled: boolean;
  confirmLabel: string;
  onCancel: () => void;
  onConfirm: () => void;
};

/** 5b 개인정보 확인 창: 다운로드 전에 항상 띄운다. 두 항목을 모두 체크해야 진행. 포커스 트랩, Esc 닫기, 닫으면 연 버튼으로 포커스 복귀. */
export function ConfirmDialog({ shorts, blurEnabled, confirmLabel, onCancel, onConfirm }: Props) {
  const CHECKS = blurEnabled ? BLUR_CHECKS : NO_BLUR_CHECKS;
  const titleId = useId();
  const ref = useRef<HTMLDivElement>(null);
  const [checked, setChecked] = useState([false, false]);
  const both = checked[0] && checked[1];
  const thumbs = shorts.filter((s) => s.download_url).slice(0, 3);

  useEffect(() => {
    const trigger = document.activeElement as HTMLElement | null;
    ref.current?.querySelector<HTMLElement>(FOCUSABLE)?.focus();
    return () => trigger?.focus();
  }, []);

  const toggle = (k: number) => setChecked((c) => c.map((v, i) => (i === k ? !v : v)));

  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key === "Escape") {
      e.preventDefault();
      onCancel();
      return;
    }
    if (e.key !== "Tab" || !ref.current) return;
    const items = Array.from(ref.current.querySelectorAll<HTMLElement>(FOCUSABLE));
    const first = items[0];
    const last = items[items.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  };

  // 작업 화면 본문(WorkScene, isolate)이 쌓임 맥락을 만들어 헤더 아래에 깔리므로 body에 그린다(NicknameDialog와 같다)
  return createPortal(
    <div className="fixed inset-0 z-50 overflow-y-auto bg-[rgba(6,6,7,0.6)] backdrop-blur-sm">
      <div className="flex min-h-full items-center justify-center px-5 py-12 md:px-10">
        <div
          ref={ref}
          role="dialog"
          aria-modal="true"
          aria-labelledby={titleId}
          onKeyDown={onKeyDown}
          className="flex w-full max-w-[560px] scene flex-col gap-[22px] rounded-2xl border border-line bg-surface p-6 shadow-modal md:p-8"
        >
          <div className="flex flex-col gap-2.5">
            <span className="text-[13px] font-semibold text-accent-text">다운로드 전 확인</span>
            <h2 id={titleId} className="m-0 font-head text-[24px] tracking-[-0.02em]">
              {blurEnabled ? "블러 결과를 확인했나요?" : "블러 없이 내려받을까요?"}
            </h2>
            <p className="m-0 text-[15px] leading-[1.6] text-fg-muted">
              {blurEnabled
                ? "내려받은 영상은 바로 다른 사람에게 보일 수 있어요. 가려야 할 얼굴과 번호판이 모두 가려졌는지(번호판은 놓칠 수 있어요), 그 밖에 보이면 안 되는 정보가 없는지 살펴봐 주세요."
                : "이 프로젝트는 블러를 끄고 만들었어요. 얼굴과 번호판이 그대로 보이니 공유해도 되는지 살펴봐 주세요."}
            </p>
          </div>

          {thumbs.length > 0 && (
            <div className="grid grid-cols-3 gap-2.5">
              {thumbs.map((s) => (
                <div key={s.short_id} className="flex min-w-0 flex-col gap-1.5">
                  <video
                    src={`${s.download_url}#t=0.1`}
                    preload="metadata"
                    muted
                    playsInline
                    aria-label={`${s.title} 첫 장면`}
                    className="aspect-[9/16] w-full rounded-lg bg-media object-cover"
                  />
                  <span className="truncate text-[13px] text-fg-muted">{s.title}</span>
                </div>
              ))}
            </div>
          )}

          <div className="flex flex-col gap-1">
            {CHECKS.map((label, k) => (
              <label key={label} className="flex cursor-pointer items-center gap-3 py-3">
                <input type="checkbox" checked={checked[k]} onChange={() => toggle(k)} className="peer sr-only" />
                <span
                  aria-hidden="true"
                  className={`grid size-[22px] flex-none place-items-center rounded-sm border-[1.5px] text-xs font-bold text-accent-ink peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-accent-text ${checked[k] ? "border-accent-text bg-accent" : "border-line-strong"}`}
                >
                  {checked[k] ? "✓" : ""}
                </span>
                <span className="text-[15px]">{label}</span>
              </label>
            ))}
          </div>

          <div className="flex justify-end gap-2.5">
            <button
              type="button"
              onClick={onCancel}
              className="flex h-12 items-center rounded-[10px] border border-line-strong px-[22px] text-[15px] font-semibold hover:bg-raised"
            >
              취소
            </button>
            <button
              type="button"
              onClick={onConfirm}
              disabled={!both}
              className={`flex h-12 items-center rounded-[10px] px-6 text-[15px] font-bold transition-transform active:scale-[0.98] ${both ? "bg-accent text-accent-ink" : "bg-raised text-fg-muted"}`}
            >
              {confirmLabel}
            </button>
          </div>
        </div>
      </div>
    </div>,
    document.body,
  );
}
