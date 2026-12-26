"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from "react";
import { createPortal } from "react-dom";
import { Logo } from "@/components/Logo";
import { CATEGORIES, type Category, type CategorySlug } from "@/components/landing/categories";
import { PlannedStage } from "@/components/landing/PlannedStage";
import { ARROW, Icon } from "@/components/landing/ui";
import { useMe } from "@/lib/auth";

/** 메뉴 미리보기: 결과물 표지가 있으면 그 사진(public/landing), 없으면(브이로그·여행일지) 받게 될 구성 그림. */
function Preview({ c, className = "", scale = 0.5 }: { c: Category; className?: string; scale?: number }) {
  if (c.cover) {
    return <img src={`/landing/${c.cover.name}.jpg`} alt="" loading="lazy" decoding="async" width={540} height={960} className={`block aspect-[9/16] object-cover ${className}`} />;
  }
  return (
    <span aria-hidden="true" className={`deck relative block aspect-[9/16] ${className}`}>
      <span className="absolute left-1/2 top-1/2 w-max" style={{ transform: `translate(-50%, -50%) scale(${scale})` }}>
        <PlannedStage kind={c.slug === "vlog" ? "vlog" : "travel"} size="sm" />
      </span>
    </span>
  );
}

const hrefOf = (c: Category) => c.href ?? `/c/${c.slug}`;

/**
 * 넓은 화면(1024px 이상) 카테고리 메뉴. 이름은 이동 링크이고, 마우스를 올리거나 키보드로 포커스하면 아래로 판이 펼쳐진다
 * (설명 한 줄, 결과 미리보기, 바로 만들기와 예시 보기 링크). 하나가 열려 있으면 옆으로 옮길 때 바로 바뀐다.
 * Esc는 판을 닫고 초점을 이름에 둔다. 포커스가 판 밖으로 나가면 닫힌다. 터치 기기에서는 이름을 누르면 바로 이동한다.
 */
export function DesktopNav({ current }: { current?: CategorySlug }) {
  const [open, setOpen] = useState<number | null>(null);
  const timer = useRef<number | undefined>(undefined);
  // Esc로 닫고 이름에 초점을 돌려줄 때, 그 포커스가 판을 다시 열지 않게 한 번 막는다.
  const quiet = useRef(false);
  useEffect(() => () => window.clearTimeout(timer.current), []);

  const show = (i: number) => {
    window.clearTimeout(timer.current);
    if (open !== null) setOpen(i);
    else timer.current = window.setTimeout(() => setOpen(i), 80);
  };
  const hide = () => {
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setOpen(null), 140);
  };

  return (
    <nav aria-label="카테고리" className="hidden lg:block">
      <ul className="m-0 flex list-none items-center gap-1 p-0">
        {CATEGORIES.map((c, i) => {
          const on = c.slug === current;
          const isOpen = open === i;
          const panelId = `nav-pop-${c.slug}`;
          return (
            <li
              key={c.slug}
              className="relative"
              onPointerEnter={(e) => e.pointerType === "mouse" && show(i)}
              onPointerLeave={(e) => e.pointerType === "mouse" && hide()}
              onFocus={() => {
                window.clearTimeout(timer.current);
                if (quiet.current) quiet.current = false;
                else setOpen(i);
              }}
              onBlur={(e) => {
                if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOpen((v) => (v === i ? null : v));
              }}
              onKeyDown={(e: ReactKeyboardEvent<HTMLLIElement>) => {
                if (e.key === "Escape" && isOpen) {
                  e.stopPropagation();
                  setOpen(null);
                  const trigger = e.currentTarget.querySelector<HTMLElement>("a");
                  if (trigger && document.activeElement !== trigger) {
                    quiet.current = true;
                    trigger.focus();
                  }
                }
              }}
            >
              <Link
                href={hrefOf(c)}
                aria-current={on ? "page" : undefined}
                aria-expanded={isOpen}
                aria-controls={panelId}
                className={`relative flex h-11 items-center gap-1 whitespace-nowrap rounded-[10px] px-3 text-[15px] font-semibold no-underline transition-colors duration-150 ${on || isOpen ? "text-fg" : "text-fg-muted"} ${isOpen ? "bg-raised" : ""}`}
              >
                {c.name}
                <svg aria-hidden="true" viewBox="0 0 12 12" className={`size-3 flex-none text-fg-subtle transition-transform duration-150 ${isOpen ? "rotate-180" : ""}`}>
                  <path d="M2.5 4.5 6 8l3.5-3.5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
                <span aria-hidden="true" className={`absolute inset-x-3 -bottom-[11px] h-0.5 bg-accent transition-opacity duration-150 ${on ? "opacity-100" : "opacity-0"}`} />
              </Link>
              {/* 위쪽 8px은 이름과 판 사이 다리(마우스가 지나가도 닫히지 않게) */}
              <div id={panelId} data-open={isOpen} className="nav-pop absolute left-0 top-full z-40 pt-3">
                <div className="flex w-[440px] gap-5 rounded-2xl border border-line bg-surface p-4 shadow-modal">
                  <Preview c={c} className="w-[104px] flex-none overflow-hidden rounded-xl" />
                  <div className="flex min-w-0 flex-col gap-2 py-1">
                    <p className="m-0 text-[17px] font-bold tracking-[-0.02em] text-ink">{c.name}</p>
                    <p className="m-0 text-[14px] leading-[1.6] text-fg-muted [text-wrap:pretty]">{c.line}</p>
                    <p className="m-0 text-[13px] leading-[1.55] text-fg-subtle">{c.input}</p>
                    <div className="mt-auto flex flex-col items-start gap-0.5 pt-2">
                      <Link
                        href={hrefOf(c)}
                        tabIndex={isOpen ? undefined : -1}
                        className="inline-flex min-h-9 items-center gap-1.5 text-[14px] font-bold text-accent-text no-underline [@media(hover:hover)]:hover:underline"
                      >
                        {c.cta ?? "바로 만들기"}
                        <Icon d={ARROW} className="hot-nudge" />
                      </Link>
                      <Link
                        href={`/c/${c.slug}`}
                        tabIndex={isOpen ? undefined : -1}
                        className="inline-flex min-h-9 items-center text-[14px] font-semibold text-fg-muted underline-offset-[3px] [@media(hover:hover)]:hover:text-fg [@media(hover:hover)]:hover:underline"
                      >
                        예시와 만드는 순서 보기
                      </Link>
                    </div>
                  </div>
                </div>
              </div>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

const START =
  "inline-flex h-11 flex-none items-center justify-center gap-1.5 whitespace-nowrap rounded-[10px] bg-accent px-4 text-[14px] font-bold text-accent-ink no-underline transition-[transform,background-color] duration-150 ease-[cubic-bezier(0.23,1,0.32,1)] active:scale-[0.97] [@media(hover:hover)]:hover:bg-accent-hover";

/** [무료로 시작]: 로그인하지 않았을 때만 보인다(읽는 동안과 로그인 화면·숏폼 올리기 화면에서는 숨긴다). 숏폼 올리기 화면(/video)으로 간다. */
export function StartButton({ className = "" }: { className?: string }) {
  const me = useMe();
  const path = usePathname();
  if (me !== null || path === "/login" || path === "/video") return null;
  return (
    <Link href="/video" className={`${START} ${className}`}>
      무료로 시작
    </Link>
  );
}

/**
 * 좁은 화면(1024px 미만) 메뉴: [메뉴] 단추를 누르면 화면 전체를 덮는 판이 열린다. 판 안은 카테고리 넷(미리보기, 한 줄 설명)과
 * 로그인하지 않았으면 [무료로 시작]·[로그인]. 열린 동안 뒤 화면 스크롤을 막고, Tab은 판 안에서만 돌며, Esc·닫기·링크로 닫힌다.
 * 닫히면 초점을 [메뉴] 단추로 돌려준다. 헤더의 뒤 흐림(backdrop-filter)이 fixed 위치를 가두므로 판은 body에 붙인다.
 */
export function MobileMenu({ current }: { current?: CategorySlug }) {
  const [open, setOpen] = useState(false);
  const btn = useRef<HTMLButtonElement>(null);
  const sheet = useRef<HTMLDivElement>(null);
  const me = useMe();
  const path = usePathname();

  useEffect(() => {
    if (!open) return;
    const root = document.documentElement;
    const prev = root.style.overflow;
    root.style.overflow = "hidden";
    sheet.current?.querySelector<HTMLElement>("[data-autofocus]")?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        return;
      }
      if (e.key !== "Tab" || !sheet.current) return;
      const items = [...sheet.current.querySelectorAll<HTMLElement>("a[href], button:not([disabled])")];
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
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      root.style.overflow = prev;
      btn.current?.focus({ preventScroll: true });
    };
  }, [open]);

  // 다른 화면으로 옮기면 닫는다.
  useEffect(() => setOpen(false), [path]);

  const close = () => setOpen(false);
  const loginHref = path === "/" || path === "/login" ? "/login" : `/login?next=${encodeURIComponent(path)}`;

  return (
    <>
      <button
        ref={btn}
        type="button"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls="site-menu"
        onClick={() => setOpen(true)}
        className="flex h-11 flex-none items-center gap-2 rounded-[10px] border border-line bg-surface px-3 text-sm font-semibold text-fg transition-colors duration-150 lg:hidden [@media(hover:hover)]:hover:bg-raised"
      >
        <svg aria-hidden="true" viewBox="0 0 16 16" className="size-4" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round">
          <path d="M2.5 5h11M2.5 11h11" />
        </svg>
        메뉴
      </button>
      {open &&
        createPortal(
          <div
            ref={sheet}
            id="site-menu"
            role="dialog"
            aria-modal="true"
            aria-label="사이트 메뉴"
            className="nav-sheet scene fixed inset-0 z-[60] flex flex-col overflow-y-auto bg-night"
          >
            <div className="flex h-[65px] flex-none items-center justify-between gap-3 border-b border-line px-5 md:px-10">
              <span onClick={close}>
                <Logo small />
              </span>
              <button
                type="button"
                data-autofocus
                onClick={close}
                className="flex h-11 items-center gap-2 rounded-[10px] border border-line px-3 text-sm font-semibold text-fg [@media(hover:hover)]:hover:bg-raised"
              >
                <svg aria-hidden="true" viewBox="0 0 16 16" className="size-4" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round">
                  <path d="M4 4l8 8M12 4l-8 8" />
                </svg>
                닫기
              </button>
            </div>
            <nav aria-label="카테고리" className="flex-1 px-5 py-6 md:px-10">
              <ul className="m-0 flex list-none flex-col p-0">
                {CATEGORIES.map((c) => {
                  const on = c.slug === current;
                  return (
                    <li key={c.slug} className="border-b border-line">
                      <Link
                        href={hrefOf(c)}
                        onClick={close}
                        aria-current={on ? "page" : undefined}
                        className="flex items-center gap-4 py-4 no-underline"
                      >
                        <Preview c={c} scale={0.26} className="w-12 flex-none overflow-hidden rounded-lg" />
                        <span className="flex min-w-0 flex-1 flex-col gap-1">
                          <span className={`text-[22px] font-bold tracking-[-0.03em] ${on ? "text-accent-text" : "text-ink"}`}>{c.name}</span>
                          <span className="text-[14px] leading-[1.55] text-fg-muted">{c.line}</span>
                        </span>
                        <Icon d={ARROW} className="text-fg-subtle" />
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </nav>
            {me === null && (
              <div className="flex flex-none flex-col gap-3 border-t border-line px-5 py-5 md:px-10">
                <Link href="/video" onClick={close} className={`${START} h-12 text-[15px]`}>
                  무료로 시작
                </Link>
                {path !== "/login" && (
                  <Link
                    href={loginHref}
                    onClick={close}
                    className="inline-flex h-12 items-center justify-center rounded-[10px] border border-line-strong text-[15px] font-semibold text-fg no-underline"
                  >
                    로그인
                  </Link>
                )}
              </div>
            )}
          </div>,
          document.body,
        )}
    </>
  );
}
