"use client";

import { useState } from "react";
import {
  AdminFrame,
  AdminStatus,
  type AdminLoad,
  H1,
  H2,
  NUM,
  P,
  duration,
  size,
  TABLE,
  TABLE_BOX,
  TD,
  TH,
  useAdminApi,
} from "@/components/admin/AdminFrame";
import type { DailyCount, InsightRange, Insights, LlmCosts, WeeklyReports } from "@/contracts/admin";

const RANGES: { key: InsightRange; label: string }[] = [
  { key: "today", label: "오늘" },
  { key: "7d", label: "7일" },
  { key: "30d", label: "30일" },
];
const JOB_KIND: Record<string, string> = {
  preprocess: "전처리",
  analyze: "분석",
  plan: "숏폼 구성",
  render: "렌더링",
  compose: "사진 구성",
  promo_render: "홍보 영상",
};

/** /admin/insights: 이미 있는 데이터로 센 서비스 지표(설계 3장). 기간은 오늘·7일·30일, 날짜는 한국 기준. */
export function InsightsScreen() {
  const [range, setRange] = useState<InsightRange>("7d");
  const load = useAdminApi<Insights>(`/api/v1/admin/insights?range=${range}`);
  const costs = useAdminApi<LlmCosts>(`/api/v1/admin/llm-costs?range=${range}`);
  const weekly = useAdminApi<WeeklyReports>("/api/v1/admin/insights/weekly-reports");
  if (load.kind === "denied" || load.kind === "error")
    return (
      <AdminFrame current="/admin/insights">
        <AdminStatus load={load} />
      </AdminFrame>
    );

  return (
    <AdminFrame current="/admin/insights">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <h1 className={H1}>인사이트</h1>
        <div role="group" aria-label="기간" className="flex overflow-hidden rounded-md border border-line">
          {RANGES.map((r) => (
            <button
              key={r.key}
              type="button"
              aria-pressed={range === r.key}
              onClick={() => setRange(r.key)}
              className={`h-11 px-4 text-sm font-semibold ${range === r.key ? "bg-accent text-accent-ink" : "bg-surface text-fg-muted hover:text-fg"}`}
            >
              {r.label}
            </button>
          ))}
        </div>
      </div>
      {load.kind !== "ok" ? <AdminStatus load={load} /> : <Metrics data={load.data} />}
      <section className="flex flex-col gap-3">
        <h2 className={H2}>LLM 비용(claude)</h2>
        <Costs load={costs} />
      </section>
      <section className="flex flex-col gap-3">
        <h2 className={H2}>주간 성과 보고(devlog)</h2>
        <Weekly load={weekly} />
      </section>
    </AdminFrame>
  );
}

function Metrics({ data }: { data: Insights }) {
  const t = data.totals;
  const tiles: [string, string][] = [
    ["가입", `${data.signups}명`],
    ["활성 사용자(최근 7일)", `${data.active_users_7d}명`],
    ["프로젝트(영상·사진)", `${t.projects} (${t.video_projects}·${t.photo_projects})`],
    ["완료율", data.completion_rate === null ? "-" : `${Math.round(data.completion_rate * 100)}% (${t.done}/${t.done + t.failed})`],
    ["올린 용량", size(t.uploaded_bytes)],
  ];
  return (
    <>
      <dl className="m-0 grid grid-cols-2 gap-px overflow-hidden rounded-sm border border-line bg-line md:grid-cols-5">
        {tiles.map(([k, v]) => (
          <div key={k} className="flex flex-col gap-1 bg-surface px-4 py-3">
            <dt className="text-xs font-semibold text-fg-subtle">{k}</dt>
            <dd className="m-0 font-mono text-[22px] tabular-nums">{v}</dd>
          </div>
        ))}
      </dl>
      <section className="flex flex-col gap-3">
        <h2 className={H2}>일별 프로젝트</h2>
        <DailyBars daily={data.daily} />
        <DailyTable daily={data.daily} />
      </section>
      <section className="flex flex-col gap-3">
        <h2 className={H2}>단계별 작업</h2>
        <p className="m-0 text-sm text-fg-muted">
          기간 안에 만든 작업. 대기는 첫 시도에 받은 작업의 대기열 시간, 처리는 성공한 작업의 마지막 시도 시간이에요(2026-12-14 전 작업은 시각이 없어 빠져요).
        </p>
        {data.jobs.length === 0 ? (
          <p className={P}>작업이 없어요.</p>
        ) : (
          <div className={TABLE_BOX}>
            <table className={TABLE}>
              <caption className="sr-only">작업 종류별 성공·실패와 시간</caption>
              <thead>
                <tr>
                  <th scope="col" className={TH}>단계</th>
                  {["작업", "성공", "실패", "진행 중", "재시도", "대기 중앙값", "대기 p90", "처리 중앙값", "처리 p90"].map((h) => (
                    <th key={h} scope="col" className={`${TH} text-right`}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.jobs.map((j) => (
                  <tr key={j.kind}>
                    <th scope="row" className={`${TD} text-left font-semibold`}>{JOB_KIND[j.kind] ?? j.kind}</th>
                    <td className={`${TD} ${NUM}`}>{j.jobs}</td>
                    <td className={`${TD} ${NUM}`}>{j.succeeded}</td>
                    <td className={`${TD} ${NUM}`}>{j.failed}</td>
                    <td className={`${TD} ${NUM}`}>{j.pending}</td>
                    <td className={`${TD} ${NUM}`}>{j.jobs ? `${Math.round((j.retried / j.jobs) * 100)}%` : "-"}</td>
                    <td className={`${TD} ${NUM}`}>{duration(j.wait_p50)}</td>
                    <td className={`${TD} ${NUM}`}>{duration(j.wait_p90)}</td>
                    <td className={`${TD} ${NUM}`}>{duration(j.run_p50)}</td>
                    <td className={`${TD} ${NUM}`}>{duration(j.run_p90)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-2">
        <section className="flex flex-col gap-3">
          <h2 className={H2}>실패 단계·까닭</h2>
          {data.failures.length === 0 ? (
            <p className={P}>실패한 프로젝트가 없어요.</p>
          ) : (
            <SimpleTable
              caption="실패한 프로젝트의 단계와 까닭"
              head={["단계", "까닭", "수"]}
              rows={data.failures.map((f) => [f.failed_stage ?? "-", f.failure_code ?? "-", f.count])}
            />
          )}
        </section>
        <section className="flex flex-col gap-3">
          <h2 className={H2}>사용자 재시도</h2>
          {data.retries.length === 0 ? (
            <p className={P}>프로젝트가 없어요.</p>
          ) : (
            <SimpleTable
              caption="재시도 횟수별 프로젝트 수"
              head={["재시도 횟수", "프로젝트"]}
              rows={data.retries.map((r) => [`${r.retry_count}번`, r.projects])}
            />
          )}
        </section>
      </div>
    </>
  );
}

/** 일별 프로젝트 수 막대 하나(계열 하나라 범례 없음). 정확한 값은 아래 표와 막대 hover에 있다. */
function DailyBars({ daily }: { daily: DailyCount[] }) {
  const total = (d: DailyCount) => d.video_projects + d.photo_projects;
  const max = Math.max(1, ...daily.map(total));
  return (
    <div aria-hidden="true" className="flex h-40 items-end gap-0.5 rounded-sm border border-line bg-surface px-3 pb-2 pt-4">
      {daily.map((d) => (
        <div key={d.day} title={`${d.day}: 프로젝트 ${total(d)}개`} className="group flex h-full min-w-0 flex-1 flex-col justify-end">
          <div
            className="w-full rounded-t-[4px] bg-accent group-hover:opacity-80"
            style={{ height: total(d) ? `${(total(d) / max) * 100}%` : "1px" }}
          />
        </div>
      ))}
    </div>
  );
}

function DailyTable({ daily }: { daily: DailyCount[] }) {
  return (
    <SimpleTable
      caption="일별 가입과 프로젝트 수"
      head={["날짜", "가입", "영상", "사진"]}
      rows={[...daily].reverse().map((d) => [d.day, d.signups, d.video_projects, d.photo_projects])}
    />
  );
}

/** 숫자 칸은 오른쪽 정렬·고정폭 숫자, 글자 칸은 왼쪽 정렬(첫 행의 값 종류로 정한다). 금액처럼 글자로 꾸민 숫자는 numericCols로 준다. */
function SimpleTable({
  caption,
  head,
  rows,
  numericCols = [],
}: {
  caption: string;
  head: string[];
  rows: (string | number)[][];
  numericCols?: number[];
}) {
  const numeric = head.map((_, i) => typeof rows[0]?.[i] === "number" || numericCols.includes(i));
  return (
    <div className={`${TABLE_BOX} max-h-[360px] overflow-y-auto`}>
      <table className={TABLE}>
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            {head.map((h, i) => (
              <th key={h} scope="col" className={`${TH} ${numeric[i] ? "text-right" : ""}`}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.join("|")}>
              {r.map((v, i) => (
                <td key={i} className={`${TD} ${numeric[i] ? NUM : ""}`}>{v}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const usd = (v: number) => `$${v.toFixed(v < 1 ? 4 : 2)}`;

/** 작업자가 알린 claude 비용(설계 3.1 구현 메모). 로컬 LLM이나 LLM을 부르지 않는 작업은 0달러로 센다. */
function Costs({ load }: { load: AdminLoad<LlmCosts> }) {
  if (load.kind !== "ok") return <AdminStatus load={load} />;
  const { total_usd, rows } = load.data;
  const unreported = rows.reduce((n, r) => n + r.unreported_jobs, 0);
  return (
    <>
      <p className="m-0 text-sm text-fg-muted">
        성공한 작업이 알린 claude 호출 비용 합이에요. 청구서와 다를 수 있어요: 실패한 시도의 비용은 빠지고, 내 Claude 로그인으로 도는 호출은
        실제로 청구되지 않아요. 날짜는 완료 시각(한국) 기준이에요.
      </p>
      <dl className="m-0 grid grid-cols-2 gap-px overflow-hidden rounded-sm border border-line bg-line md:max-w-[480px]">
        <div className="flex flex-col gap-1 bg-surface px-4 py-3">
          <dt className="text-xs font-semibold text-fg-subtle">합계</dt>
          <dd className="m-0 font-mono text-[22px] tabular-nums">{usd(total_usd)}</dd>
        </div>
        <div className="flex flex-col gap-1 bg-surface px-4 py-3">
          <dt className="text-xs font-semibold text-fg-subtle">비용 모름(옛 작업자)</dt>
          <dd className="m-0 font-mono text-[22px] tabular-nums">{unreported}건</dd>
        </div>
      </dl>
      {rows.length === 0 ? (
        <p className={P}>기간 안에 성공한 작업이 없어요.</p>
      ) : (
        <SimpleTable
          caption="날짜·단계별 LLM 비용"
          head={["날짜", "단계", "비용(USD)", "작업", "비용 모름"]}
          numericCols={[2]}
          rows={[...rows]
            .sort((a, b) => b.day.localeCompare(a.day) || a.kind.localeCompare(b.kind))
            .map((r) => [r.day, JOB_KIND[r.kind] ?? r.kind, usd(r.cost_usd), r.jobs, r.unreported_jobs])}
        />
      )}
    </>
  );
}

function Weekly({ load }: { load: AdminLoad<WeeklyReports> }) {
  if (load.kind !== "ok") return <AdminStatus load={load} />;
  if (!load.data.connected)
    return <p className={P}>연결 안 됨: 서버에 주간 보고 폴더가 붙어 있지 않아요(운영 compose의 읽기 전용 볼륨).</p>;
  if (load.data.reports.length === 0) return <p className={P}>보고 없음: 아직 주간 보고(weekly-*.json)가 없어요.</p>;
  return (
    <SimpleTable
      caption="최근 8주 주간 보고"
      head={["주", "기간", "받은 게시물", "연결 게시물", "기준선 조회", "제안"]}
      rows={load.data.reports.map((w) => [
        w.week,
        `${w.start} ~ ${w.end}`,
        w.posts,
        w.linked,
        w.baseline_views === null ? "-" : Math.round(w.baseline_views),
        Object.entries(w.suggest).filter(([, v]) => v).map(([k, v]) => `${k}=${v}`).join(", ") || "-",
      ])}
    />
  );
}
