"use client";

import { useEffect } from "react";
import { usePathname } from "next/navigation";
import { sendBeacon } from "@/lib/api";

// 모듈 변수라 개발 strict 모드가 효과를 두 번 돌려도 같은 경로는 한 번만 보낸다.
let lastPath: string | null = null;
let firstVisit = true;

/** 경로가 바뀔 때마다(첫 방문 포함) 방문 비콘을 보낸다. 쿠키·브라우저 저장소를 쓰지 않는다. */
export function VisitBeacon() {
  const pathname = usePathname();
  useEffect(() => {
    if (!pathname || pathname === lastPath) return;
    lastPath = pathname;
    // document.referrer는 처음 문서를 열 때의 값이라 화면 안 이동에는 붙이지 않는다.
    let referrerHost: string | null = null;
    if (firstVisit && document.referrer) {
      try {
        const host = new URL(document.referrer).hostname;
        if (host && host !== window.location.hostname) referrerHost = host;
      } catch {}
    }
    firstVisit = false;
    sendBeacon({ path: pathname, referrer_host: referrerHost });
  }, [pathname]);
  return null;
}
