"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { NicknameDialog } from "@/components/NicknameDialog";
import { logoutAndGo, useMe } from "@/lib/auth";

const CHIP = "flex h-11 flex-none items-center whitespace-nowrap rounded-md border border-line px-3 text-sm font-semibold text-fg-muted hover:text-fg";
const ITEM = "flex h-11 w-full items-center rounded-sm px-3 text-left text-sm font-semibold hover:bg-raised";

/**
 * 헤더 오른쪽 계정 영역. 로그인했으면 닉네임 버튼 하나(누르면 [닉네임 바꾸기]·[로그아웃] 메뉴), 아니면 [로그인].
 * 버튼 하나로 합쳐 좁은 화면에서도 헤더가 넘치지 않게 한다. 읽는 동안에는 비워 둔다.
 */
export function AuthMenu() {
  const me = useMe();
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        box.current?.querySelector<HTMLElement>("button")?.focus();
      }
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  if (me === undefined) return null;
  if (!me) {
    const next = typeof window === "undefined" ? "/" : window.location.pathname;
    if (next === "/login") return null; // 로그인 화면에서 같은 화면으로 가는 버튼은 두지 않는다
    return (
      <Link href={next === "/" ? "/login" : `/login?next=${encodeURIComponent(next)}`} className={`${CHIP} no-underline`}>
        로그인
      </Link>
    );
  }

  const label = me.nickname ?? me.name ?? "내 계정";
  return (
    <div ref={box} className="relative min-w-0">
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`계정 메뉴: ${label}`}
        onClick={() => setOpen((v) => !v)}
        className={`${CHIP} min-w-0 max-w-[132px] gap-1 md:max-w-[168px]`}
      >
        <span className="truncate">{label}</span>
        <span aria-hidden="true" className="text-xs">▾</span>
      </button>
      {open && (
        <div role="menu" className="absolute right-0 top-full z-20 mt-2 flex w-44 flex-col rounded-sm border border-line-strong bg-surface p-1">
          {me.nickname && (
            <button
              type="button"
              role="menuitem"
              className={ITEM}
              onClick={() => {
                setOpen(false);
                setEditing(true);
              }}
            >
              닉네임 바꾸기
            </button>
          )}
          <button type="button" role="menuitem" className={ITEM} onClick={() => void logoutAndGo()}>
            로그아웃
          </button>
        </div>
      )}
      {editing && me.nickname && <NicknameDialog current={me.nickname} required={false} onClose={() => setEditing(false)} />}
    </div>
  );
}
