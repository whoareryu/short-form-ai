"use client";

import Link from "next/link";
import { AdminFrame, AdminStatus, H1, H2, P, useAdminApi } from "@/components/admin/AdminFrame";
import type { AdminMe, Security } from "@/contracts/admin";

const SECTIONS = [
  { href: "/admin/users", title: "고객", text: "가입자별 프로젝트·완료·실패·숏폼 수, 올린 용량, 최근 활동. 이메일은 가려서 보여요." },
  { href: "/admin/insights", title: "인사이트", text: "가입 추이, 프로젝트·작업 수, 단계별 성공·실패, 대기·처리 시간, 주간 보고." },
  { href: "/admin/visits", title: "방문", text: "일별 화면 방문과 API 요청, 많이 본 화면, 들어온 곳, 국가." },
  { href: "/admin/security", title: "감지", text: "부적절한 접근을 숫자 규칙으로 찾아 보여 줘요. 막는 것은 Cloudflare에서 직접 해요." },
  { href: "/admin/resources", title: "리소스", text: "서버 CPU·메모리·디스크, GPU 작업자, 작업 대기열, R2 용량, LLM·인스타 할당량, IP별 요청을 열 때마다 새로 읽어요." },
  { href: "/admin/agents", title: "에이전트 맵", text: "개발 에이전트와 서브에이전트, 가드레일 훅, 매일 도는 자동 루틴, 서비스 런타임 흐름을 그림으로 봐요." },
  { href: "/admin/plan", title: "기획·기능 현황", text: "기획 단계별 진행률과 지금까지 만든 기능을 영역·상태·근거 PR과 함께 표로 봐요." },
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
          <p className={P}>{load.data.nickname ?? "관리자"} 님으로 들어왔어요.</p>
          <ul className="m-0 grid list-none grid-cols-1 gap-px overflow-hidden rounded-sm border border-line bg-line p-0 md:grid-cols-2">
            {SECTIONS.map((s) => (
              <li key={s.href} className="bg-surface">
                <Link href={s.href} className="flex h-full flex-col gap-2 p-5 no-underline hover:bg-raised">
                  <span className={`${H2} text-fg`}>{s.title}</span>
                  <span className="text-sm leading-[1.6] text-fg-muted">{s.text}</span>
                  {s.href === "/admin/security" && <HighCount />}
                </Link>
              </li>
            ))}
          </ul>
        </>
      )}
    </AdminFrame>
  );
}

/** 관리자 판정(/me)이 통과한 뒤에만 그려져 감지를 부른다(관리자 아닌 접속이 거절 기록을 두 번 남기지 않게). */
function HighCount() {
  const security = useAdminApi<Security>("/api/v1/admin/security?hours=24");
  if (security.kind !== "ok") return null;
  const high = security.data.counts.high;
  return <span className={`text-sm font-semibold ${high > 0 ? "text-danger" : "text-fg-muted"}`}>지난 24시간 높음 {high}건</span>;
}
