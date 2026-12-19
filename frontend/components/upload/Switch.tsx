"use client";

import { useId } from "react";

/** 켜기/끄기 한 줄: 이름과 상태, 스위치, 아래 안내. 주인공 화면의 블러 스위치와 같은 모양이다. */
export function Switch({
  label,
  checked,
  onChange,
  disabled,
  note,
  danger = false,
}: {
  label: string;
  checked: boolean;
  onChange: (v: boolean) => void;
  disabled: boolean;
  note: string;
  danger?: boolean;
}) {
  const noteId = useId();
  return (
    <div className="flex flex-col gap-2 border-b border-line py-4">
      <div className="flex items-center justify-between gap-4">
        <div className="flex flex-col gap-0.5">
          <span className="text-[15px] font-semibold">{label}</span>
          <span className="text-[13px] text-fg-subtle">{checked ? "켜짐" : "꺼짐"}</span>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={checked}
          aria-label={label}
          aria-describedby={noteId}
          disabled={disabled}
          onClick={() => onChange(!checked)}
          className={`relative box-border h-7 w-12 flex-none rounded-full transition-[background] duration-200 disabled:opacity-40 ${checked ? "bg-accent" : "bg-off"}`}
        >
          <span className={`absolute top-1 size-5 rounded-full bg-white transition-[left] duration-200 ${checked ? "left-[24px]" : "left-1"}`} />
        </button>
      </div>
      <span id={noteId} className={`text-[13px] leading-[1.55] ${danger ? "text-danger" : "text-fg-muted"}`}>
        {note}
      </span>
    </div>
  );
}
