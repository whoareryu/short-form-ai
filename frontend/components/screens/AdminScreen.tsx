"use client";

import Link from "next/link";
import { AdminFrame, AdminStatus, H1, H2, P, useAdminApi } from "@/components/admin/AdminFrame";
import type { AdminMe } from "@/contracts/admin";

const SECTIONS = [
  { href: "/admin/users", title: "고객", text: "가입자별 프로젝트·완료·실패·숏폼 수, 올린 용량, 최근 활동. 이메일은 가려서 보여요." },
  { href: "/admin/insights", title: "인사이트", text: "가입 추이, 프로젝트·작업 수, 단계별 성공·실패, 대기·처리 시간, 주간 보고." },
];

/** /admin: 관리자 대시보드 첫 화면. 화면은 안내만 바꾸고, 실제 보호는 서버가 모든 관리자 API에서 한다. */
export function AdminScreen() {
  const load = useAdminApi<AdminMe>("/api/v1/admin/me");
  return (
    <AdminFrame current="/admin">
      <AdminStatus load={load} />
      {load.kind === "ok" && (
        <>
          <h1 className={H1}>관리자 대시보드</h1>
          <p className={P}>{load.data.nickname ?? "관리자"} 님으로 들어왔어요. 방문 로그와 접근 감지는 차례로 추가돼요.</p>
          <ul className="m-0 grid list-none grid-cols-1 gap-px overflow-hidden rounded-sm border border-line bg-line p-0 md:grid-cols-2">
            {SECTIONS.map((s) => (
              <li key={s.href} className="bg-surface">
                <Link href={s.href} className="flex h-full flex-col gap-2 p-5 no-underline hover:bg-raised">
                  <span className={`${H2} text-fg`}>{s.title}</span>
                  <span className="text-sm leading-[1.6] text-fg-muted">{s.text}</span>
                </Link>
              </li>
            ))}
          </ul>
        </>
      )}
    </AdminFrame>
  );
}
