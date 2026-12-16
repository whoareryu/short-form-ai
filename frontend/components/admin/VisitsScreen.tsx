"use client";

import { useState } from "react";
import { AdminFrame, AdminStatus, H1, H2, P, Segmented, SimpleTable, useAdminApi } from "@/components/admin/AdminFrame";
import type { InsightRange, Visits } from "@/contracts/admin";

const RANGES: { key: InsightRange; label: string }[] = [
  { key: "today", label: "오늘" },
  { key: "7d", label: "7일" },
  { key: "30d", label: "30일" },
];

/** /admin/visits: 화면 방문(비콘)과 API 요청 수, 상위 경로·참조 도메인·국가(설계 4장). 날짜는 한국 기준. */
export function VisitsScreen() {
  const [range, setRange] = useState<InsightRange>("7d");
  const load = useAdminApi<Visits>(`/api/v1/admin/visits?range=${range}`);
  if (load.kind === "denied" || load.kind === "error")
    return (
      <AdminFrame current="/admin/visits">
        <AdminStatus load={load} />
      </AdminFrame>
    );

  return (
    <AdminFrame current="/admin/visits">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <h1 className={H1}>방문</h1>
        <Segmented label="기간" options={RANGES} value={range} onChange={setRange} />
      </div>
      {load.kind !== "ok" ? <AdminStatus load={load} /> : <VisitTables data={load.data} />}
    </AdminFrame>
  );
}

function VisitTables({ data }: { data: Visits }) {
  const visits = data.days.reduce((n, d) => n + d.visits, 0);
  const requests = data.days.reduce((n, d) => n + d.api_requests, 0);
  if (visits === 0 && requests === 0)
    return <p className={P}>이 기간에 기록된 방문이 없어요. 방문 기록은 수집을 켠 뒤부터 쌓여요.</p>;
  return (
    <>
      <dl className="m-0 grid grid-cols-2 gap-px overflow-hidden rounded-sm border border-line bg-line md:max-w-[480px]">
        {([["화면 방문", visits], ["API 요청", requests]] as const).map(([k, v]) => (
          <div key={k} className="flex flex-col gap-1 bg-surface px-4 py-3">
            <dt className="text-xs font-semibold text-fg-subtle">{k}</dt>
            <dd className="m-0 font-mono text-[22px] tabular-nums">{v.toLocaleString("ko-KR")}</dd>
          </div>
        ))}
      </dl>
      <section className="flex flex-col gap-3">
        <h2 className={H2}>일별</h2>
        <SimpleTable
          caption="일별 화면 방문과 API 요청 수"
          head={["날짜", "화면 방문", "API 요청"]}
          rows={[...data.days].reverse().map((d) => [d.day, d.visits, d.api_requests])}
        />
      </section>
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-2">
        <section className="flex flex-col gap-3">
          <h2 className={H2}>많이 본 화면</h2>
          {data.top_paths.length === 0 ? (
            <p className={P}>화면 방문이 없어요.</p>
          ) : (
            <SimpleTable caption="방문 수 상위 경로 20개" head={["경로", "방문"]} rows={data.top_paths.map((p) => [p.path, p.count])} />
          )}
        </section>
        <div className="flex flex-col gap-8">
          <section className="flex flex-col gap-3">
            <h2 className={H2}>들어온 곳</h2>
            {data.top_referrers.length === 0 ? (
              <p className={P}>다른 사이트에서 들어온 방문이 없어요.</p>
            ) : (
              <SimpleTable caption="참조 도메인 상위 10개" head={["도메인", "방문"]} rows={data.top_referrers.map((r) => [r.host, r.count])} />
            )}
          </section>
          <section className="flex flex-col gap-3">
            <h2 className={H2}>국가</h2>
            {data.countries.length === 0 ? (
              <p className={P}>국가 정보가 없어요.</p>
            ) : (
              <SimpleTable
                caption="국가별 수"
                head={["국가", "수"]}
                rows={data.countries.map((c) => [c.country === "??" ? "모름" : c.country, c.count])}
              />
            )}
          </section>
        </div>
      </div>
    </>
  );
}
