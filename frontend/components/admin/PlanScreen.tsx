"use client";

import { useState, type ReactNode } from "react";
import { AdminFrame, AdminStatus, H1, H2, P, Segmented, TABLE, TABLE_BOX, TD, TH, useAdminApi } from "@/components/admin/AdminFrame";
import {
  type Area,
  AREAS,
  type Feature,
  FEATURE_LABEL,
  FEATURES,
  type FeatureStatus,
  ONE_LINER,
  PLAN_BASIS,
  PLAN_RECORDED_AT,
  STEP_LABEL,
  type StepStatus,
  type Track,
  TRACKS,
} from "@/components/admin/planData";
import type { AdminMe } from "@/contracts/admin";

/** /admin/plan: 기획 단계 진행률과 만든 기능 표. 데이터는 planData.ts(정적), 새 API를 부르지 않는다. */
export function PlanScreen() {
  const load = useAdminApi<AdminMe>("/api/v1/admin/me");
  return (
    <AdminFrame current="/admin/plan">
      <AdminStatus load={load} />
      {load.kind === "ok" && (
        <>
          <header className="flex flex-col gap-3">
            <div className="flex flex-wrap items-end justify-between gap-3">
              <h1 className={H1}>기획·기능 현황</h1>
              <span className="rounded-md border border-line px-2.5 py-1 font-mono text-xs text-fg-muted">{PLAN_RECORDED_AT} 기준</span>
            </div>
            <p className="m-0 text-xs text-fg-subtle">근거 {PLAN_BASIS}. 기록으로 확인되지 않은 상태는 &quot;확인 필요&quot;로 뒀어요.</p>
          </header>
          <Intro />
          <Tracks />
          <AreaChart />
          <FeatureTable />
        </>
      )}
    </AdminFrame>
  );
}

function Section({ title, text, children }: { title: string; text?: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-4 border-t border-line pt-8">
      <div className="flex flex-col gap-1">
        <h2 className={H2}>{title}</h2>
        {text && <p className="m-0 max-w-[640px] text-sm leading-[1.6] text-fg-muted">{text}</p>}
      </div>
      {children}
    </section>
  );
}

const STATUS_ORDER: FeatureStatus[] = ["live", "dev", "off", "plan", "unknown"];
/** 상태 표시: 운영 중은 인사이트 막대처럼 옅은 면에 강조 노랑 윗줄, 나머지는 먹색 계열과 경고 살구색 */
const FEATURE_FILL: Record<FeatureStatus, string> = {
  live: "border-t-2 border-accent bg-white/20",
  dev: "bg-white/50",
  off: "border border-line-strong bg-[repeating-linear-gradient(135deg,var(--color-line-strong)_0_2px,transparent_2px_6px)]",
  plan: "border border-line-strong",
  unknown: "border border-dashed border-warn bg-warn-soft",
};
const FEATURE_BADGE: Record<FeatureStatus, string> = {
  live: "bg-accent-soft text-accent-text",
  dev: "bg-raised text-fg",
  off: "border border-line-strong text-fg-muted",
  plan: "border border-dashed border-line-strong text-fg-subtle",
  unknown: "bg-warn-soft text-warn",
};

function Badge({ status }: { status: FeatureStatus }) {
  return <span className={`inline-block whitespace-nowrap rounded-md px-2 py-0.5 text-xs font-semibold ${FEATURE_BADGE[status]}`}>{FEATURE_LABEL[status]}</span>;
}

function Intro() {
  const count = (s: FeatureStatus) => FEATURES.filter((f) => f.status === s).length;
  return (
    <section className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] lg:items-end">
      <figure className="m-0 flex flex-col gap-3 border-l-2 border-accent pl-5">
        <blockquote className="m-0 font-head text-title-sub text-fg">{ONE_LINER}</blockquote>
        <figcaption className="text-xs text-fg-subtle">CutPick 한 줄 정의 · docs/plans/planA.md 1장</figcaption>
      </figure>
      <dl className="m-0 grid grid-cols-2 gap-px overflow-hidden rounded-sm border border-line bg-line">
        <div className="col-span-2 flex items-baseline justify-between bg-surface px-4 py-3">
          <dt className="text-xs font-semibold text-fg-subtle">표에 넣은 기능</dt>
          <dd className="m-0 font-mono text-[28px] tabular-nums">{FEATURES.length}</dd>
        </div>
        {STATUS_ORDER.map((s) => (
          <div key={s} className="flex items-center justify-between gap-2 bg-surface px-4 py-3">
            <dt>
              <Badge status={s} />
            </dt>
            <dd className="m-0 font-mono text-[22px] tabular-nums">{count(s)}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

const STEP_FILL: Record<StepStatus, string> = {
  done: "bg-accent",
  partial: "bg-[linear-gradient(90deg,var(--color-accent)_50%,transparent_50%)] border border-accent",
  plan: "border border-line-strong",
  unknown: "border border-dashed border-warn bg-warn-soft",
};
const STEP_TEXT: Record<StepStatus, string> = { done: "text-accent-text", partial: "text-fg", plan: "text-fg-subtle", unknown: "text-warn" };

function progress(t: Track) {
  const score = t.steps.reduce((n, s) => n + (s.status === "done" ? 1 : s.status === "partial" ? 0.5 : 0), 0);
  return Math.round((score / t.steps.length) * 100);
}

function Tracks() {
  return (
    <Section title="기획 단계 진행" text="기획 문서마다 단계를 한 칸씩 놓았어요. 채운 칸은 완료, 반만 채운 칸은 구현은 됐고 측정이 남은 것, 빈 칸은 계획, 점선은 확인 필요예요. 일부는 반으로 셌어요.">
      <ul aria-label="단계 상태 범례" className="m-0 flex list-none flex-wrap gap-x-5 gap-y-2 p-0 text-xs text-fg-muted">
        {(Object.keys(STEP_LABEL) as StepStatus[]).map((s) => (
          <li key={s} className="flex items-center gap-2">
            <span aria-hidden="true" className={`h-3 w-6 rounded-[3px] ${STEP_FILL[s]}`} />
            {STEP_LABEL[s]}
          </li>
        ))}
      </ul>
      <div className="flex flex-col gap-10">
        {TRACKS.map((t) => (
          <TrackView key={t.name} t={t} />
        ))}
      </div>
    </Section>
  );
}

function TrackView({ t }: { t: Track }) {
  const pct = progress(t);
  return (
    <article className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-1">
        <div className="flex flex-col gap-0.5">
          <h3 className="m-0 font-head text-[18px] font-semibold tracking-[-0.01em]">{t.name}</h3>
          <span className="font-mono text-xs text-fg-subtle">
            {t.doc} · {t.period}
          </span>
        </div>
        <span className="font-mono text-[28px] leading-none tabular-nums">
          {pct}
          <span className="text-base text-fg-muted">%</span>
        </span>
      </div>
      <div role="img" aria-label={`${t.name} 진행률 ${pct}%`} className="flex gap-1">
        {t.steps.map((s, i) => (
          <span key={`${s.code}-${i}`} title={`${s.code} ${s.name}: ${STEP_LABEL[s.status]}`} className={`h-4 min-w-0 flex-1 rounded-[3px] ${STEP_FILL[s.status]}`} />
        ))}
      </div>
      <ol className="m-0 grid list-none grid-cols-1 gap-px overflow-hidden rounded-sm border border-line bg-line p-0 md:grid-cols-2 lg:grid-cols-4">
        {t.steps.map((s, i) => (
          <li key={`${s.code}-${i}`} className="flex flex-col gap-1 bg-surface px-4 py-3">
            <span className="flex items-baseline justify-between gap-2">
              <span className="text-sm font-semibold">
                <span className="mr-2 font-mono text-xs text-fg-subtle">{s.code}</span>
                {s.name}
              </span>
              <span className={`whitespace-nowrap text-xs font-semibold ${STEP_TEXT[s.status]}`}>{STEP_LABEL[s.status]}</span>
            </span>
            <span className="text-xs leading-[1.5] text-fg-muted">{s.note}</span>
          </li>
        ))}
      </ol>
    </article>
  );
}

function AreaChart() {
  const rows = AREAS.map((a) => {
    const fs = FEATURES.filter((f) => f.areas.includes(a));
    return { area: a, total: fs.length, by: STATUS_ORDER.map((s) => [s, fs.filter((f) => f.status === s).length] as const) };
  });
  const max = Math.max(...rows.map((r) => r.total));
  return (
    <Section title="영역별 기능 수" text="여러 영역에 걸친 기능은 영역마다 한 번씩 셌어요. 막대 안 칸은 상태별 수예요.">
      <div className="flex flex-col gap-3 rounded-sm border border-line bg-surface p-4 md:p-5">
        {rows.map((r) => (
          <div key={r.area} className="grid grid-cols-[64px_minmax(0,1fr)_32px] items-center gap-3">
            <span className="text-sm font-semibold">{r.area}</span>
            <div className="flex h-6 gap-0.5" style={{ width: `${(r.total / max) * 100}%` }}>
              {r.by
                .filter(([, n]) => n > 0)
                .map(([s, n]) => (
                  <span key={s} title={`${r.area} ${FEATURE_LABEL[s]} ${n}개`} className={`rounded-[3px] ${FEATURE_FILL[s]}`} style={{ flexGrow: n, flexBasis: 0 }} />
                ))}
            </div>
            <span className="text-right font-mono text-sm tabular-nums">{r.total}</span>
          </div>
        ))}
        <ul aria-label="상태 범례" className="m-0 mt-1 flex list-none flex-wrap gap-x-5 gap-y-2 border-t border-line p-0 pt-3 text-xs text-fg-muted">
          {STATUS_ORDER.map((s) => (
            <li key={s} className="flex items-center gap-2">
              <span aria-hidden="true" className={`h-3 w-6 rounded-[3px] ${FEATURE_FILL[s]}`} />
              {FEATURE_LABEL[s]}
            </li>
          ))}
        </ul>
      </div>
      <table className="sr-only">
        <caption>영역별 상태별 기능 수</caption>
        <thead>
          <tr>
            <th scope="col">영역</th>
            {STATUS_ORDER.map((s) => (
              <th key={s} scope="col">{FEATURE_LABEL[s]}</th>
            ))}
            <th scope="col">합계</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.area}>
              <th scope="row">{r.area}</th>
              {r.by.map(([s, n]) => (
                <td key={s}>{n}</td>
              ))}
              <td>{r.total}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Section>
  );
}

type Filter = "전체" | Area;

function FeatureTable() {
  const [filter, setFilter] = useState<Filter>("전체");
  const rows: Feature[] = filter === "전체" ? FEATURES : FEATURES.filter((f) => f.areas.includes(filter));
  return (
    <Section title="기능 표" text="머지된 PR과 코드 경로로 확인한 기능이에요. 근거의 #숫자는 GitHub PR 번호예요.">
      <div className="overflow-x-auto">
        <Segmented<Filter>
          label="영역"
          options={(["전체", ...AREAS] as Filter[]).map((k) => ({ key: k, label: k }))}
          value={filter}
          onChange={setFilter}
        />
      </div>
      <div className={TABLE_BOX}>
        <table className={TABLE}>
          <caption className="sr-only">기능별 영역, 상태, 사용자 경로, 근거</caption>
          <thead>
            <tr>
              {["기능", "영역", "상태", "사용자 경로", "근거"].map((h) => (
                <th key={h} scope="col" className={TH}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((f) => (
              <tr key={f.name}>
                <th scope="row" className={`${TD} min-w-[170px] whitespace-normal md:min-w-[220px] text-left font-semibold`}>
                  {f.name}
                  {f.note && <span className="mt-0.5 block text-xs font-normal text-fg-subtle">{f.note}</span>}
                </th>
                <td className={TD}>
                  <span className="flex gap-1">
                    {f.areas.map((a) => (
                      <span key={a} className="rounded-md border border-line px-1.5 py-0.5 text-xs text-fg-muted">{a}</span>
                    ))}
                  </span>
                </td>
                <td className={TD}>
                  <Badge status={f.status} />
                </td>
                <td className={`${TD} font-mono text-xs text-fg-muted`}>{f.routes.join(" ")}</td>
                <td className={`${TD} font-mono text-xs text-fg-muted`}>{f.evidence}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className={P}>
        {rows.length}개 표시 중. 새 기능이 머지되면 <code className="font-mono text-sm">frontend/components/admin/planData.ts</code>에 손으로 더해요.
      </p>
    </Section>
  );
}
