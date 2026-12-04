const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

export type Provider = "google" | "kakao";

/** 백엔드가 제공자 동의 화면으로 보내는 주소. 백엔드 로그인 API가 생기면 이 경로로 맞춘다. */
export const loginUrl = (provider: Provider, next = "/") =>
  `${API_BASE}/api/v1/auth/${provider}/login?next=${encodeURIComponent(next)}`;

/** 로그인 실패로 돌아올 때 백엔드가 붙이는 `?error=` 값과 안내 문구. */
export const LOGIN_ERRORS: Record<string, string> = {
  cancelled: "로그인을 취소했어요. 다시 시도해 주세요.",
  expired: "로그인 시간이 지났어요. 처음부터 다시 시도해 주세요.",
  failed: "로그인하지 못했어요. 잠시 뒤 다시 시도해 주세요.",
};
