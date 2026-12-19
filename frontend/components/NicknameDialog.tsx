"use client";

import { type FormEvent, type KeyboardEvent, useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ApiError } from "@/lib/api";
import { logoutAndGo, NICKNAME_PATTERN, setNickname } from "@/lib/auth";

const FOCUSABLE = "input, button:not([disabled])";
const RULE = "2~12자, 한글·영문·숫자·_만 쓸 수 있어요.";

type Props = {
  /** 지금 닉네임. 처음 정할 때는 null. */
  current: string | null;
  /** 처음 정할 때는 닫을 수 없다(닉네임이 있어야 활동할 수 있다). */
  required: boolean;
  onClose?: () => void;
};

/** 닉네임 설정 창. 포커스 트랩, (선택일 때) Esc 닫기, 닫으면 연 버튼으로 포커스 복귀. */
export function NicknameDialog({ current, required, onClose }: Props) {
  const titleId = useId();
  const hintId = useId();
  const ref = useRef<HTMLDivElement>(null);
  const [value, setValue] = useState(current ?? "");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const close = required ? undefined : onClose;

  useEffect(() => {
    const trigger = document.activeElement as HTMLElement | null;
    ref.current?.querySelector<HTMLElement>("input")?.focus();
    return () => trigger?.focus();
  }, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const nickname = value.trim();
    if (!NICKNAME_PATTERN.test(nickname)) {
      setError(RULE);
      return;
    }
    if (nickname === current) {
      close?.();
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await setNickname(nickname);
      close?.();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) setError("이미 다른 사람이 쓰는 닉네임이에요.");
      else if (err instanceof ApiError && err.status === 422) setError(RULE);
      else setError("저장하지 못했어요. 잠시 뒤 다시 시도해 주세요.");
    } finally {
      setSaving(false);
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
          role="dialog"
          aria-modal="true"
          aria-labelledby={titleId}
          onKeyDown={onKeyDown}
          onClick={(e) => e.stopPropagation()}
          className="flex w-full max-w-[440px] scene flex-col gap-[22px] rounded-2xl border border-line bg-surface p-6 shadow-modal md:p-8"
        >
          <div className="flex flex-col gap-2.5">
            <h2 id={titleId} className="m-0 font-head text-[24px] tracking-[-0.02em]">
              {required ? "닉네임을 정해 주세요" : "닉네임 바꾸기"}
            </h2>
            <p className="m-0 text-[15px] leading-[1.6] text-fg-muted">
              {required ? "CutPick에서는 닉네임으로 활동해요. 나중에 언제든 바꿀 수 있어요." : "새 닉네임을 입력해 주세요."}
            </p>
          </div>
          <form onSubmit={submit} className="flex flex-col gap-[22px]" noValidate>
            <div className="flex flex-col gap-2">
              <label htmlFor={`${titleId}-input`} className="text-sm font-semibold">
                닉네임
              </label>
              <input
                id={`${titleId}-input`}
                value={value}
                onChange={(e) => {
                  setValue(e.target.value);
                  setError(null);
                }}
                maxLength={12}
                name="nickname"
                autoComplete="nickname"
                spellCheck={false}
                aria-invalid={error ? true : undefined}
                aria-describedby={hintId}
                className="h-12 rounded-[10px] border border-line-strong bg-bg px-4 text-[15px] text-fg focus:border-accent-text"
              />
              <span id={hintId} role={error ? "alert" : undefined} className={`text-sm ${error ? "text-danger" : "text-fg-subtle"}`}>
                {error ?? RULE}
              </span>
            </div>
            <div className="flex items-center justify-end gap-2.5">
              {required && (
                // 처음 정하는 창은 닫을 수 없으니, 잘못 로그인한 경우 빠져나갈 길을 둔다
                <button
                  type="button"
                  onClick={() => void logoutAndGo("/login")}
                  className="mr-auto text-sm font-semibold text-fg-muted underline underline-offset-[3px] hover:text-fg"
                >
                  다른 계정으로 로그인
                </button>
              )}
              {close && (
                <button
                  type="button"
                  onClick={close}
                  className="flex h-12 items-center rounded-[10px] border border-line-strong px-[22px] text-[15px] font-semibold hover:bg-raised"
                >
                  취소
                </button>
              )}
              <button
                type="submit"
                disabled={saving}
                className="flex h-12 items-center rounded-[10px] bg-accent px-6 text-[15px] font-bold text-accent-ink transition-transform active:scale-[0.98] disabled:opacity-60"
              >
                {saving ? "저장하는 중…" : "저장"}
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>,
    document.body,
  );
}
