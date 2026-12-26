"use client";

import { useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import { AppHeader } from "@/components/AppHeader";
import { ADMIN_ONLY } from "@/contracts/admin";
import { api, ApiError } from "@/lib/api";
import { useMe } from "@/lib/auth";

export type AdminLoad<T> =
  | { kind: "loading" }
  | { kind: "ok"; data: T }
  | { kind: "denied" }
  | { kind: "notfound" }
  | { kind: "error" };

/**
 * 관리자 API 하나를 읽는다. 실제 보호는 서버가 한다.
 * 로그인하지 않았으면 부르지 않고 notfound로 둔다(401이면 api()가 로그인 화면으로 보내 관리자 화면이 있다는 것을 드러낸다).
 */
export function useAdminApi<T>(path: string): AdminLoad<T> {
  const me = useMe();
  const signedIn = me === undefined ? undefined : me !== null;
  const [state, setState] = useState<{ path: string; load: AdminLoad<T> }>({ path, load: { kind: "loading" } });
  useEffect(() => {
    if (!signedIn) return;
    let alive = true;
    api<T>(path).then(
      (data) => alive && setState({ path, load: { kind: "ok", data } }),
      (e) => {
        if (!alive) return;
        const kind = e instanceof ApiError && e.error === ADMIN_ONLY ? "denied" : e instanceof ApiError && e.status === 404 ? "notfound" : "error";
        setState({ path, load: { kind } });
      },
    );
    return () => {
      alive = false;
    };
  }, [path, signedIn]);
  if (signedIn === false) return { kind: "notfound" };
  return state.path === path ? state.load : { kind: "loading" };
}

export const H1 = "m-0 font-head text-[32px] leading-[1.12] tracking-[-0.04em] md:text-[44px]";
export const H2 = "m-0 font-head text-[20px] leading-[1.3] tracking-[-0.02em]";
export const P = "m-0 text-base leading-[1.6] text-fg-muted";
/** 표: 패널 안 1px 선, 숫자 칸은 오른쪽 정렬·고정폭 숫자 */
export const TABLE_BOX = "overflow-x-auto rounded-sm border border-line bg-surface";
export const TABLE = "w-full border-collapse text-sm";
export const TH = "whitespace-nowrap border-b border-line px-3 py-2 text-left text-xs font-semibold text-fg-subtle";
export const TD = "whitespace-nowrap border-b border-line px-3 py-2 align-top";
export const NUM = "text-right font-mono tabular-nums";
export const BUTTON = "flex h-11 flex-none items-center rounded-md border border-line px-3 text-sm font-semibold text-fg-muted hover:text-fg disabled:opacity-50";

const NAV = [
  { href: "/admin", label: "요약" },
  { href: "/admin/users", label: "고객" },
  { href: "/admin/insights", label: "인사이트" },
  { href: "/admin/visits", label: "방문" },
  { href: "/admin/security", label: "감지" },
  { href: "/admin/resources", label: "리소스" },
  { href: "/admin/agents", label: "에이전트" },
  { href: "/admin/plan", label: "기획" },
] as const;

/**
 * 관리자 화면 공통 틀: 헤더, 관리자 메뉴, 본문. 지금 메뉴는 강조 노랑 밑줄로 표시한다.
 * 관리자 메뉴와 본문은 /auth/me의 is_admin이 true일 때만 그린다. 아니면 '찾을 수 없어요'만 보여 관리자 화면이 있다는 것을 드러내지 않는다.
 */
export function AdminFrame({ current, children }: { current: (typeof NAV)[number]["href"]; children: ReactNode }) {
  const me = useMe();
  return (
    <>
      <AppHeader nav={false} />
      <main id="main" className="mx-auto flex w-full max-w-[1200px] flex-col gap-8 px-5 py-10 md:px-10 md:py-14">
        {me?.is_admin ? (
          <>
            <nav aria-label="관리자 메뉴" className="flex gap-5 overflow-x-auto whitespace-nowrap border-b border-line text-sm font-semibold">
              {NAV.map((n) => (
                <Link
                  key={n.href}
                  href={n.href}
                  aria-current={n.href === current ? "page" : undefined}
                  className={`-mb-px border-b-2 pb-2 no-underline ${n.href === current ? "border-accent-text text-fg" : "border-transparent text-fg-muted hover:text-fg"}`}
                >
                  {n.label}
                </Link>
              ))}
            </nav>
            {children}
          </>
        ) : (
          <AdminStatus load={{ kind: me === undefined ? "loading" : "notfound" }} />
        )}
      </main>
    </>
  );
}

/** 숫자 칸은 오른쪽 정렬·고정폭 숫자, 글자 칸은 왼쪽 정렬(첫 행의 값 종류로 정한다). 금액처럼 글자로 꾸민 숫자는 numericCols로 준다. */
export function SimpleTable({
  caption,
  head,
  rows,
  numericCols = [],
}: {
  caption: string;
  head: string[];
  rows: (string | number)[][];
  numericCols?: number[];
}) {
  const numeric = head.map((_, i) => typeof rows[0]?.[i] === "number" || numericCols.includes(i));
  return (
    <div className={`${TABLE_BOX} max-h-[360px] overflow-y-auto`}>
      <table className={TABLE}>
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            {head.map((h, i) => (
              <th key={h} scope="col" className={`${TH} ${numeric[i] ? "text-right" : ""}`}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.join("|")}>
              {r.map((v, i) => (
                <td key={i} className={`${TD} ${numeric[i] ? NUM : ""}`}>{v}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** 몇 개 중 하나를 고르는 버튼 묶음(기간·시간 창). 인사이트의 기간 선택과 같은 모양. */
export function Segmented<K extends string | number>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: { key: K; label: string }[];
  value: K;
  onChange: (key: K) => void;
}) {
  return (
    <div role="group" aria-label={label} className="flex overflow-hidden rounded-md border border-line">
      {options.map((o) => (
        <button
          key={o.key}
          type="button"
          aria-pressed={value === o.key}
          onClick={() => onChange(o.key)}
          className={`h-11 px-4 text-sm font-semibold ${value === o.key ? "bg-accent text-accent-ink" : "bg-surface text-fg-muted hover:text-fg"}`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

/** 불러오기 상태별 안내. ok가 아니면 이것만 보인다. */
export function AdminStatus({ load }: { load: AdminLoad<unknown> }) {
  if (load.kind === "loading") return <div aria-busy="true" aria-label="불러오는 중" className="h-10 w-2/5 rounded-sm bg-raised" />;
  // 관리자가 아니어도(denied) 관리자 화면이 있다는 것을 드러내지 않게 '찾을 수 없어요'와 같게 보인다.
  if (load.kind === "denied" || load.kind === "notfound")
    return (
      <>
        <h1 className={H1}>찾을 수 없어요</h1>
        <p className={P}>주소를 다시 확인해 주세요.</p>
      </>
    );
  if (load.kind === "error")
    return (
      <>
        <h1 className={H1}>불러오지 못했어요</h1>
        <p className={P}>잠시 뒤 다시 열어 주세요.</p>
      </>
    );
  return null;
}

/** ISO 시각 → 한국 시간 "2026-12-16 09:30". */
export function kst(iso: string): string {
  return new Date(iso).toLocaleString("sv-SE", { timeZone: "Asia/Seoul", hour12: false }).slice(0, 16);
}

/** 초 → "12초" / "3.4분" / "1.2시간". 표본이 없으면 "-". */
export function duration(sec: number | null): string {
  if (sec === null) return "-";
  if (sec < 60) return `${Math.round(sec)}초`;
  if (sec < 3600) return `${(sec / 60).toFixed(1)}분`;
  return `${(sec / 3600).toFixed(1)}시간`;
}

/** 바이트 → "0B" / "12KB" / "412MB" / "1.2GB". */
export function size(n: number): string {
  if (n >= 1024 ** 3) return `${(n / 1024 ** 3).toFixed(1)}GB`;
  if (n >= 1024 ** 2) return `${Math.round(n / 1024 ** 2)}MB`;
  if (n >= 1024) return `${Math.round(n / 1024)}KB`;
  return `${n}B`;
}
