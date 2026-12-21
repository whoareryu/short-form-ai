import { useEffect, useState } from "react";
import type { DeleteMeRequest, Me, Provider, SetNicknameRequest } from "@/contracts/auth";
import { ACCESS_RESTRICTED, api, ApiError, ME_PATH } from "@/lib/api";

export type { Provider };

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

/** 백엔드가 제공자 동의 화면으로 보내는 주소. 끝나면 next로 돌아온다. */
export const loginUrl = (provider: Provider, next = "/") =>
  `${API_BASE}/api/v1/auth/${provider}/login?next=${encodeURIComponent(next)}`;

/** 로그인 실패로 돌아올 때 백엔드가 붙이는 `?error=` 값과 안내 문구. */
export const LOGIN_ERRORS: Record<string, string> = {
  cancelled: "로그인을 취소했어요. 다시 시도해 주세요.",
  expired: "로그인 시간이 지났어요. 처음부터 다시 시도해 주세요.",
  failed: "로그인하지 못했어요. 잠시 뒤 다시 시도해 주세요.",
  access_restricted: "지금은 개발 중이라 초대된 사용자만 이용할 수 있어요.",
};

/** 지금 로그인한 사용자. 로그인하지 않았거나(401) 초대되지 않은 계정이면(403 access_restricted) null. */
export async function getMe(): Promise<Me | null> {
  try {
    return await api<Me>(ME_PATH);
  } catch (e) {
    if (e instanceof ApiError && (e.status === 401 || e.error === ACCESS_RESTRICTED)) return null;
    throw e;
  }
}

/** 세션 쿠키를 지운다(204). */
export const logout = () => api<void>("/api/v1/auth/logout", { method: "POST" });

/** 세션을 지우고 첫 화면으로 간다. 실패해도 이동한다(헤더가 다시 로그인 상태를 읽는다). */
export async function logoutAndGo(to = "/") {
  try {
    await logout();
  } finally {
    window.location.assign(to);
  }
}

/** 탈퇴 확인 문구. 사용자가 그대로 입력해야 지운다. */
export const WITHDRAW_PHRASE: DeleteMeRequest["confirm"] = "탈퇴";

/** 탈퇴: 계정·프로젝트·영상을 바로 지운다(204, 세션 쿠키도 지운다). 처리 중 작업이 있으면 409 AccountBusy. */
export async function deleteAccount(): Promise<void> {
  const body: DeleteMeRequest = { confirm: WITHDRAW_PHRASE };
  await api<void>(ME_PATH, { method: "DELETE", body: JSON.stringify(body) });
  publishMe(null);
}

/** 닉네임 규칙(백엔드와 같은 규칙). */
export const NICKNAME_PATTERN = /^[가-힣A-Za-z0-9_]{2,12}$/;

/** 닉네임을 정한다. 성공하면 모든 useMe가 새 값을 받는다. */
export async function setNickname(nickname: string): Promise<Me> {
  const body: SetNicknameRequest = { nickname };
  const me = await api<Me>("/api/v1/auth/me/nickname", { method: "PUT", body: JSON.stringify(body) });
  publishMe(me);
  return me;
}

// 페이지 안에서 로그인 정보를 한 번만 읽고 함께 쓴다(헤더·업로드 화면·닉네임 창).
let cached: Promise<Me | null> | null = null;
const listeners = new Set<(me: Me | null) => void>();

/** 로그인 정보(null = 로그인 안 함). 백엔드에 닿지 못하면 던지고, 실패는 기억하지 않아 다음 호출에서 다시 묻는다. */
export function loadMe(): Promise<Me | null> {
  cached ??= getMe().catch((e) => {
    cached = null;
    throw e;
  });
  return cached;
}

function publishMe(me: Me | null) {
  cached = Promise.resolve(me);
  listeners.forEach((f) => f(me));
}

/** undefined = 아직 모름(또는 백엔드에 닿지 못함). */
export function useMe(): Me | null | undefined {
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  useEffect(() => {
    let alive = true;
    loadMe().then(
      (m) => alive && setMe(m),
      () => {},
    );
    listeners.add(setMe);
    return () => {
      alive = false;
      listeners.delete(setMe);
    };
  }, []);
  return me;
}
