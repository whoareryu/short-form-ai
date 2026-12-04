import type { ErrorBody } from "@/contracts/editing";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

export const ME_PATH = "/api/v1/auth/me";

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
    throw new ApiError(response.status, body.error ?? "HTTPError", body.detail ?? text);
  }
  return (text ? JSON.parse(text) : undefined) as T;
}
