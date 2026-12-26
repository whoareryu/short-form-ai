"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { NicknameDialog } from "@/components/NicknameDialog";
import { WithdrawDialog } from "@/components/WithdrawDialog";
import { logoutAndGo, useMe } from "@/lib/auth";

// 헤더 오른쪽 칩: 로고와 같은 줄 가운데에 서는 44px 높이(터치 대상). 마우스가 있는 기기에서만 hover 색이 바뀐다.
const CHIP =
  "flex h-11 flex-none items-center whitespace-nowrap rounded-[10px] border border-line bg-surface px-3 text-sm font-semibold text-fg transition-[background-color,border-color] duration-150 [@media(hover:hover)]:hover:border-line-strong [@media(hover:hover)]:hover:bg-raised";
const ITEM = "flex h-11 w-full items-center rounded-lg px-3 text-left text-sm font-semibold text-fg [@media(hover:hover)]:hover:bg-raised";

/**
 * 헤더 오른쪽 계정 영역. 로그인했으면 닉네임 버튼 하나(누르면 [내 작업]·[닉네임 바꾸기]·[로그아웃]·[탈퇴하기] 메뉴, 관리자면 맨 위에 [대시보드]), 아니면 [로그인].
 * 관리자 여부는 /auth/me의 is_admin만 본다. 관리자 API를 부르면 일반 사용자에게 403이 나 보안 감지가 오발한다.
 * 버튼 하나로 합쳐 좁은 화면에서도 헤더가 넘치지 않게 한다. 읽는 동안에는 비워 둔다.
 */
export function AuthMenu() {
  const me = useMe();
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const [withdrawing, setWithdrawing] = useState(false);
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
        className={`${CHIP} min-w-0 max-w-[156px] gap-2 pl-1.5 md:max-w-[200px]`}
      >
        <span aria-hidden="true" className="grid size-7 flex-none place-items-center rounded-full bg-accent-soft text-[13px] font-bold text-accent-text">
          {label.slice(0, 1)}
        </span>
        <span className="truncate">{label}</span>
        <svg aria-hidden="true" viewBox="0 0 12 12" className={`size-3 flex-none text-fg-subtle transition-transform duration-150 ${open ? "rotate-180" : ""}`}>
          <path d="M2.5 4.5 6 8l3.5-3.5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>
      {open && (
        <div role="menu" className="absolute right-0 top-full z-20 mt-2 flex w-48 flex-col rounded-xl border border-line bg-surface p-1 shadow-[0_12px_32px_-12px_rgb(15_23_42/0.25)]">
          {me.is_admin && (
            <Link href="/admin" role="menuitem" className={`${ITEM} no-underline`} onClick={() => setOpen(false)}>
              대시보드
            </Link>
          )}
          <Link href="/projects" role="menuitem" className={`${ITEM} no-underline`} onClick={() => setOpen(false)}>
            내 작업
          </Link>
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
          <div aria-hidden="true" className="my-1 h-px bg-line" />
          <button
            type="button"
            role="menuitem"
            className={ITEM}
            onClick={() => {
              setOpen(false);
              setWithdrawing(true);
            }}
          >
            탈퇴하기
          </button>
        </div>
      )}
      {editing && me.nickname && <NicknameDialog current={me.nickname} required={false} onClose={() => setEditing(false)} />}
      {withdrawing && <WithdrawDialog onClose={() => setWithdrawing(false)} />}
    </div>
  );
}
