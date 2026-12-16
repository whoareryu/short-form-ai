import type { BeaconBody } from "@/contracts/beacon";
import type { ErrorBody } from "@/contracts/editing";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

export const ME_PATH = "/api/v1/auth/me";
/** 개발 중 허용 목록에 없는 계정(403). 로그인 화면이 같은 이름의 `?error=`로 안내한다. */
export const ACCESS_RESTRICTED = "access_restricted";

/** 백엔드 오류. error는 오류 이름(예: ProjectNotFound, InvalidStateTransition), status는 HTTP 상태. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly error: string,
    readonly detail: unknown,
  ) {
    super(`API ${status} ${error}`);
  }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (typeof init.body === "string" && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  // 로그인 세션 쿠키(cutpick_session)를 함께 보낸다. 백엔드 CORS가 allow_credentials로 받는다.
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers, cache: "no-store", credentials: "include" });
  const text = await response.text();
  if (!response.ok) {
    let body: Partial<ErrorBody> = {};
    try {
      body = JSON.parse(text);
    } catch {}
    // 세션이 없거나 끝났다: 어느 화면이든 로그인한 뒤 지금 주소로 돌아온다. /auth/me는 로그인 여부를 묻는 요청이라 제외한다.
    if (response.status === 401 && path !== ME_PATH && typeof window !== "undefined") {
      const here = window.location.pathname + window.location.search;
      if (window.location.pathname !== "/login") window.location.assign(`/login?next=${encodeURIComponent(here)}`);
    }
    // 초대되지 않은 계정의 세션이다: 어느 화면이든 로그인 화면에서 안내한다(다른 계정으로 다시 로그인할 수 있다).
    if (response.status === 403 && body.error === ACCESS_RESTRICTED && typeof window !== "undefined") {
      if (window.location.pathname !== "/login") window.location.assign(`/login?error=${ACCESS_RESTRICTED}`);
    }
    throw new ApiError(response.status, body.error ?? "HTTPError", body.detail ?? text);
  }
  return (text ? JSON.parse(text) : undefined) as T;
}

/** 방문 비콘. 로그인 쿠키 없이 보내고 결과·실패는 무시한다(화면에 영향 없음). 페이지를 떠나도 보내지도록 keepalive. */
export function sendBeacon(body: BeaconBody): void {
  fetch(`${API_BASE}/api/v1/beacon`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    credentials: "omit",
    keepalive: true,
  }).catch(() => {});
}
