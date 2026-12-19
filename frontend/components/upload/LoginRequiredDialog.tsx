"use client";

import { type KeyboardEvent, useEffect, useId, useRef } from "react";

const FOCUSABLE = "button:not([disabled])";

/** 로그인하지 않은 채 영상을 고르면 띄우는 안내 창. 포커스 트랩, Esc 닫기, 닫으면 연 버튼으로 포커스 복귀. */
export function LoginRequiredDialog({
  onLogin,
  onClose,
  message = "로그인 후 영상을 올릴 수 있어요.",
}: {
  onLogin: () => void;
  onClose: () => void;
  message?: string;
}) {
  const titleId = useId();
  const descId = useId();
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const trigger = document.activeElement as HTMLElement | null;
    ref.current?.querySelector<HTMLElement>(FOCUSABLE)?.focus();
    return () => trigger?.focus();
  }, []);

  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key === "Escape") {
      e.preventDefault();
      onClose();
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

  return (
    <div className="fixed inset-0 z-50 overflow-y-auto bg-[rgba(6,6,7,0.6)] backdrop-blur-sm" onClick={onClose}>
      <div className="flex min-h-full items-center justify-center px-5 py-12 md:px-10">
        <div
          ref={ref}
          role="dialog"
          aria-modal="true"
          aria-labelledby={titleId}
          aria-describedby={descId}
          onKeyDown={onKeyDown}
          onClick={(e) => e.stopPropagation()}
          className="flex w-full max-w-[440px] scene flex-col gap-[22px] rounded-2xl border border-line bg-surface p-6 shadow-modal md:p-8"
        >
          <div className="flex flex-col gap-2.5">
            <h2 id={titleId} className="m-0 font-head text-[24px] tracking-[-0.02em]">
              로그인이 필요해요
            </h2>
            <p id={descId} className="m-0 text-[15px] leading-[1.6] text-fg-muted">
              {message}
            </p>
          </div>
          <div className="flex justify-end gap-2.5">
            <button
              type="button"
              onClick={onClose}
              className="flex h-12 items-center rounded-[10px] border border-line-strong px-[22px] text-[15px] font-semibold hover:bg-raised"
            >
              닫기
            </button>
            <button type="button" onClick={onLogin} className="flex h-12 items-center rounded-[10px] bg-accent px-6 text-[15px] font-bold text-accent-ink transition-transform active:scale-[0.98]">
              로그인하기
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
