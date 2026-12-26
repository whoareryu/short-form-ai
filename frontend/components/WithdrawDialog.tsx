"use client";

import { type FormEvent, type KeyboardEvent, useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ApiError } from "@/lib/api";
import { deleteAccount, WITHDRAW_PHRASE } from "@/lib/auth";

const FOCUSABLE = "input, button:not([disabled])";

/** 탈퇴 확인 창. 지워지는 것을 보여 주고 확인 문구를 그대로 입력해야 지운다. 끝나면 첫 화면으로 간다. */
export function WithdrawDialog({ onClose }: { onClose: () => void }) {
  const titleId = useId();
  const hintId = useId();
  const ref = useRef<HTMLDivElement>(null);
  const [value, setValue] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const ready = value.trim() === WITHDRAW_PHRASE;
  const close = deleting ? undefined : onClose;

  useEffect(() => {
    const trigger = document.activeElement as HTMLElement | null;
    ref.current?.querySelector<HTMLElement>("input")?.focus();
    return () => trigger?.focus();
  }, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!ready || deleting) return;
    setDeleting(true);
    setError(null);
    try {
      await deleteAccount();
      window.location.assign("/");
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) setError("아직 만들고 있는 영상이 있어요. 작업이 끝난 뒤 다시 시도해 주세요.");
      else setError("탈퇴하지 못했어요. 잠시 뒤 다시 시도해 주세요.");
      setDeleting(false);
    }
  }

  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key === "Escape" && close) {
      e.preventDefault();
      close();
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

  // 헤더(backdrop-filter)가 fixed의 기준 상자가 되므로 body에 그린다
  return createPortal(
    <div className="fixed inset-0 z-50 overflow-y-auto bg-[rgba(6,6,7,0.6)] backdrop-blur-sm" onClick={close}>
      <div className="flex min-h-full items-center justify-center px-5 py-12 md:px-10">
        <div
          ref={ref}
          role="alertdialog"
          aria-modal="true"
          aria-labelledby={titleId}
          aria-describedby={`${titleId}-desc`}
          onKeyDown={onKeyDown}
          onClick={(e) => e.stopPropagation()}
          className="flex w-full max-w-[440px] scene flex-col gap-[22px] rounded-2xl border border-line bg-surface p-6 shadow-modal md:p-8"
        >
          <div className="flex flex-col gap-2.5">
            <h2 id={titleId} className="m-0 font-head text-[24px] tracking-[-0.02em]">
              탈퇴할까요?
            </h2>
            <div id={`${titleId}-desc`} className="flex flex-col gap-2.5 text-[15px] leading-[1.6] text-fg-muted">
              <p className="m-0">탈퇴하면 아래 내용이 바로 지워지고 되돌릴 수 없어요.</p>
              <ul className="m-0 flex flex-col gap-1 rounded-xl border border-line bg-bg px-4 py-3 text-fg">
                <li>계정 정보(이메일·이름·닉네임)와 로그인 기록</li>
                <li>만든 프로젝트와 받아쓰기·요청문</li>
                <li>올린 원본과 만든 숏폼 영상</li>
              </ul>
            </div>
          </div>
          <form onSubmit={submit} className="flex flex-col gap-[22px]" noValidate>
            <div className="flex flex-col gap-2">
              <label htmlFor={`${titleId}-input`} className="text-sm font-semibold">
                확인을 위해 &lsquo;{WITHDRAW_PHRASE}&rsquo;를 입력해 주세요
              </label>
              <input
                id={`${titleId}-input`}
                value={value}
                onChange={(e) => {
                  setValue(e.target.value);
                  setError(null);
                }}
                name="confirm"
                autoComplete="off"
                spellCheck={false}
                aria-invalid={error ? true : undefined}
                aria-describedby={hintId}
                className="h-12 rounded-[10px] border border-line-strong bg-bg px-4 text-[15px] text-fg focus:border-danger"
              />
              <span id={hintId} role={error ? "alert" : undefined} className={`text-sm ${error ? "text-danger" : "text-fg-subtle"}`}>
                {error ?? "진행 중인 영상 작업이 있으면 끝난 뒤에 탈퇴할 수 있어요."}
              </span>
            </div>
            <div className="flex items-center justify-end gap-2.5">
              <button
                type="button"
                onClick={close}
                disabled={deleting}
                className="flex h-12 items-center rounded-[10px] border border-line-strong px-[22px] text-[15px] font-semibold hover:bg-raised disabled:opacity-60"
              >
                취소
              </button>
              <button
                type="submit"
                disabled={!ready || deleting}
                className="flex h-12 items-center rounded-[10px] border border-danger bg-danger-soft px-6 text-[15px] font-bold text-danger transition-transform active:scale-[0.98] disabled:opacity-50"
              >
                {deleting ? "지우는 중…" : "탈퇴하기"}
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>,
    document.body,
  );
}
