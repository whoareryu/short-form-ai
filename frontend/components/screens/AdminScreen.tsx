"use client";

import { useEffect, useState } from "react";
import { AppHeader } from "@/components/AppHeader";
import { ADMIN_ONLY, type AdminMe } from "@/contracts/admin";
import { api, ApiError } from "@/lib/api";

type State = { kind: "loading" } | { kind: "ok"; me: AdminMe } | { kind: "denied" } | { kind: "error" };

const H1 = "m-0 font-head text-[32px] leading-[1.12] tracking-[-0.04em] md:text-[44px]";
const P = "m-0 text-base leading-[1.6] text-fg-muted";

/** /admin: 관리자 대시보드 틀. 화면은 안내만 바꾸고, 실제 보호는 서버가 모든 관리자 API에서 한다. */
export function AdminScreen() {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    // 401·access_restricted는 api()가 로그인 화면으로 보낸다.
    api<AdminMe>("/api/v1/admin/me").then(
      (me) => setState({ kind: "ok", me }),
      (e) => setState({ kind: e instanceof ApiError && e.error === ADMIN_ONLY ? "denied" : "error" }),
    );
  }, []);

  return (
    <>
      <AppHeader />
      <main id="main" className="mx-auto flex w-full max-w-[960px] flex-col gap-6 px-5 py-10 md:px-10 md:py-16">
        {state.kind === "loading" && <div aria-busy="true" aria-label="관리자 확인 중" className="h-10 w-2/5 rounded-sm bg-raised" />}
        {state.kind === "denied" && (
          <>
            <h1 className={H1}>관리자만 볼 수 있어요</h1>
            <p className={P}>이 화면은 관리자로 등록된 계정에서만 열려요.</p>
          </>
        )}
        {state.kind === "error" && (
          <>
            <h1 className={H1}>불러오지 못했어요</h1>
            <p className={P}>잠시 뒤 다시 열어 주세요.</p>
          </>
        )}
        {state.kind === "ok" && (
          <>
            <h1 className={H1}>관리자 대시보드</h1>
            <p className={P}>{state.me.nickname ?? "관리자"} 님으로 들어왔어요. 고객 정보, 인사이트, 방문 로그, 접근 감지는 차례로 추가돼요.</p>
          </>
        )}
      </main>
    </>
  );
}
