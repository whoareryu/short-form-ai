import type { ErrorBody } from "@/contracts/editing";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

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
  // 쿠키를 쓰지 않는다. 백엔드 CORS가 credentials를 허용하지 않으므로 include로 보내면 브라우저가 막는다.
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers, cache: "no-store" });
  const text = await response.text();
  if (!response.ok) {
    let body: Partial<ErrorBody> = {};
    try {
      body = JSON.parse(text);
    } catch {}
    throw new ApiError(response.status, body.error ?? "HTTPError", body.detail ?? text);
  }
  return (text ? JSON.parse(text) : undefined) as T;
}
