"use client";

import type { ReactNode } from "react";
import { AdminFrame, AdminStatus, H1, H2, P, useAdminApi } from "@/components/admin/AdminFrame";
import {
  AGENTS_RECORDED_AT,
  ALWAYS_ON,
  DAILY,
  ENTRY,
  EVENTS,
  HOOK_STAGES,
  MAIN,
  type Node,
  OWNER_LABEL,
  type Owner,
  PERIODIC,
  SUBAGENTS,
} from "@/components/admin/agentsData";
import type { AdminMe } from "@/contracts/admin";

/** /admin/agents: 이 저장소에서 일하는 에이전트와 자동 루틴의 구조도. 데이터는 agentsData.ts(정적). */
export function AgentsScreen() {
  const load = useAdminApi<AdminMe>("/api/v1/admin/me");
  return (
    <AdminFrame current="/admin/agents">
      <AdminStatus load={load} />
      {load.kind === "ok" && (
        <>
          <header className="flex flex-col gap-3">
            <h1 className={H1}>에이전트 맵</h1>
            <p className={`${P} max-w-[640px]`}>
              누가 지시를 받고, 누구에게 맡기고, 무엇이 사람 없이 정해진 시각에 도는지. 저장소의 에이전트·훅·타이머 파일에서 옮겨 그렸어요.
            </p>
            <p className="m-0 text-xs text-fg-subtle">기록 시점 {AGENTS_RECORDED_AT}</p>
          </header>
          <DevAgents />
          <Hooks />
          <Routines />
          <Runtime />
        </>
      )}
    </AdminFrame>
  );
}

function Section({ title, text, children }: { title: string; text: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-4 border-t border-line pt-8">
      <div className="flex flex-col gap-1">
        <h2 className={H2}>{title}</h2>
        <p className="m-0 max-w-[640px] text-sm leading-[1.6] text-fg-muted">{text}</p>
      </div>
      {children}
    </section>
  );
}

function PathText({ children }: { children: ReactNode }) {
  return <span className="break-all font-mono text-xs text-fg-subtle">{children}</span>;
}

/** 아래 방향 화살표. lg 이상에서 오른쪽을 보게 하려면 lg:-rotate-90을 준다. */
function Arrow({ className = "" }: { className?: string }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 16 24" className={`h-6 w-4 flex-none text-line-strong ${className}`}>
      <path d="M8 0v20M2 14l6 7 6-7" fill="none" stroke="currentColor" strokeWidth="1.5" />
    </svg>
  );
}

/** 갈래 선: 좁은 화면은 왼쪽 세로 줄기에서 가지, 넓은 화면은 위 가로 버스에서 내려오는 가지. */
function Rail({ cols, inset, children }: { cols: string; inset: string; children: ReactNode }) {
  return (
    <div className="relative">
      <span aria-hidden="true" className={`absolute top-0 hidden h-px bg-line-strong lg:block ${inset}`} />
      <ol className={`m-0 grid list-none gap-3 border-l border-line-strong p-0 pl-5 lg:border-l-0 lg:pl-0 lg:pt-5 ${cols}`}>{children}</ol>
    </div>
  );
}

function RailItem({ children }: { children: ReactNode }) {
  return (
    <li className="relative flex">
      <span aria-hidden="true" className="absolute -left-5 top-6 h-px w-5 bg-line-strong lg:-top-5 lg:left-1/2 lg:h-5 lg:w-px" />
      {children}
    </li>
  );
}

function DevAgents() {
  return (
    <Section title="개발 에이전트" text="사람은 메인 세션에만 지시해요. 메인 세션이 영역을 나눠 서브에이전트에게 맡기고, 서브에이전트는 다시 맡기지 못해요.">
      <div className="grid items-center gap-3 lg:grid-cols-[minmax(0,1fr)_auto_minmax(0,2fr)] lg:gap-5">
        <ul className="m-0 flex list-none flex-col gap-3 p-0">
          {ENTRY.map((n) => (
            <li key={n.name} className="flex flex-col gap-1 rounded-sm border border-line bg-surface p-4">
              <span className="font-head text-base font-semibold">{n.name}</span>
              <span className="text-sm leading-[1.5] text-fg-muted">{n.text}</span>
              <PathText>{n.path}</PathText>
            </li>
          ))}
        </ul>
        <Arrow className="mx-auto lg:-rotate-90" />
        <div className="flex flex-col gap-3 rounded-sm border border-line-strong bg-raised p-5">
          <span className="font-head text-[22px] font-bold leading-[1.25] tracking-[-0.02em]">{MAIN.name}</span>
          <span className="text-sm leading-[1.6] text-fg-muted">{MAIN.text}</span>
          <ol aria-label="일하는 순서" className="m-0 flex list-none flex-wrap items-center gap-x-1.5 gap-y-2 p-0">
            {MAIN.steps.map((s, i) => (
              <li key={s} className="flex items-center gap-1.5 text-sm">
                {i > 0 && <span aria-hidden="true" className="text-fg-subtle">›</span>}
                <span className="rounded-md border border-line px-2 py-1">
                  <span className="mr-1 font-mono text-xs text-fg-subtle">{i + 1}</span>
                  {s}
                </span>
              </li>
            ))}
          </ol>
          <PathText>{MAIN.path}</PathText>
        </div>
      </div>
      <Arrow className="mx-auto lg:ml-[66.6%]" />
      <Rail cols="lg:grid-cols-6" inset="left-[calc(100%/12)] right-[calc(100%/12)]">
        {SUBAGENTS.map((a) => (
          <RailItem key={a.name}>
            <div className="flex w-full flex-col gap-2 rounded-sm border border-line bg-surface p-4">
              <span className="font-mono text-sm font-semibold text-fg">{a.name}</span>
              <span className="text-sm leading-[1.5] text-fg-muted">{a.text}</span>
              <span className="mt-auto flex flex-col gap-1 border-t border-line pt-2">
                <span className="text-xs text-fg-muted">맡은 곳 <span className="font-mono text-fg">{a.scope}</span></span>
                <span className="text-xs text-fg-subtle">{a.limit}</span>
              </span>
            </div>
          </RailItem>
        ))}
      </Rail>
      <p className="m-0 text-xs text-fg-subtle">출처 .claude/rules/orchestrator.md, .claude/agents/*.md</p>
    </Section>
  );
}

function Hooks() {
  return (
    <Section title="가드레일 훅" text="도구 호출 한 번이 지나는 순서대로 걸린 검사예요. 막히면 에이전트가 고쳐서 다시 부르고, 검사를 끄지 않아요.">
      <Rail cols="lg:grid-cols-4" inset="left-[12.5%] right-[12.5%]">
        {HOOK_STAGES.map((s, i) => (
          <RailItem key={s.stage}>
            <div className="flex w-full flex-col gap-3">
              <div className="flex flex-col gap-0.5">
                <span className="font-head text-base font-semibold">
                  <span className="mr-2 font-mono text-xs text-fg-subtle">{i + 1}</span>
                  {s.stage}
                </span>
                <span className="font-mono text-xs text-fg-subtle">{s.event}</span>
              </div>
              {s.hooks.map((h) => (
                <NodeCard key={h.name} n={h} />
              ))}
            </div>
          </RailItem>
        ))}
      </Rail>
      <p className="m-0 text-xs text-fg-subtle">출처 .claude/settings.json, .claude/hooks/</p>
    </Section>
  );
}

function NodeCard({ n }: { n: Node }) {
  return (
    <div className="flex flex-col gap-1 rounded-sm border border-line bg-surface p-4">
      <span className="text-sm font-semibold">{n.name}</span>
      <span className="text-sm leading-[1.5] text-fg-muted">{n.text}</span>
      <PathText>{n.path}</PathText>
    </div>
  );
}

const LANES: Owner[] = ["studio", "backend", "harness", "devlog"];
const X0 = 104;
const X1 = 940;
const LANE_H = 46;
const hx = (h: number) => X0 + ((X1 - X0) * h) / 24;

/** 하루 24시간 위에 타이머를 담당별 줄로 놓은 그림. 주기 단위는 아래 두 줄에 눈금으로. */
function Clock() {
  const top = 34;
  const periodicTop = top + LANES.length * LANE_H;
  const height = periodicTop + PERIODIC.length * 30 + 12;
  return (
    <div className="overflow-x-auto rounded-sm border border-line bg-sunken">
      <svg viewBox={`0 0 960 ${height}`} role="img" aria-label="하루 24시간 자동 루틴 시각표. 자세한 목록은 아래에 있어요." className="block h-auto w-full min-w-[880px]">
        {[0, 3, 6, 9, 12, 15, 18, 21, 24].map((h) => (
          <g key={h}>
            <line x1={hx(h)} x2={hx(h)} y1={top - 8} y2={height - 8} className="stroke-line" strokeWidth="1" />
            <text x={hx(h)} y={16} textAnchor="middle" className="fill-fg-subtle font-mono text-[11px]">
              {String(h).padStart(2, "0")}
            </text>
          </g>
        ))}
        {LANES.map((owner, li) => {
          const y = top + li * LANE_H + LANE_H / 2;
          const items = DAILY.filter((d) => d.owner === owner);
          return (
            <g key={owner}>
              <text x={12} y={y + 4} className="fill-fg-muted text-[12px] font-semibold">
                {OWNER_LABEL[owner]}
              </text>
              <line x1={X0} x2={X1} y1={y} y2={y} className="stroke-line-strong" strokeWidth="1" strokeDasharray="2 4" />
              {items.map((d, i) => {
                const weekly = !d.days.startsWith("매일");
                const below = i > 0 && d.hour - items[i - 1].hour < 2;
                const x = hx(d.hour);
                const anchor = x > X1 - 30 ? "end" : "middle";
                return (
                  <g key={d.unit} opacity={d.off ? 0.4 : undefined}>
                    <title>{`${d.days} ${d.name}${d.off ? ` (꺼짐: ${d.off})` : ""}`}</title>
                    <circle cx={x} cy={y} r={5} className={weekly ? "fill-sunken stroke-fg" : "fill-fg stroke-fg"} strokeWidth="1.5" strokeDasharray={d.off ? "2 2" : undefined} />
                    <text x={anchor === "end" ? x + 4 : x} y={below ? y + 20 : y - 10} textAnchor={anchor} className="fill-fg font-mono text-[11px]">
                      {d.days.replace("매일 ", "").replace("요일", "")}
                    </text>
                  </g>
                );
              })}
            </g>
          );
        })}
        {PERIODIC.map((p, i) => {
          const y = periodicTop + i * 30 + 15;
          const step = p.minutes / 60;
          const n = Math.round(24 / step);
          return (
            <g key={p.unit} opacity={p.off ? 0.4 : undefined}>
              <title>{`${p.every} ${p.name}${p.off ? ` (꺼짐: ${p.off})` : ""}`}</title>
              <text x={12} y={y + 4} className="fill-fg-muted text-[12px] font-semibold">
                {p.every.replace("마다", "")}
              </text>
              {Array.from({ length: n }, (_, k) => (
                <line key={k} x1={hx(k * step)} x2={hx(k * step)} y1={y - 5} y2={y + 5} className="stroke-fg-subtle" strokeWidth="1" />
              ))}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

function Routines() {
  const sorted = [...DAILY].sort((a, b) => a.hour - b.hour);
  return (
    <Section
      title="자동 루틴"
      text="운영 PC의 systemd 타이머와 GitHub Actions. 채운 점은 매일, 빈 점은 주 1회, 아래 눈금 줄은 주기로 도는 것이에요. 흐린 것은 운영 PC에서 꺼져 있어요. 시각은 한국 시간이에요."
    >
      <Clock />
      <ul className="m-0 grid list-none grid-cols-1 gap-px overflow-hidden rounded-sm border border-line bg-line p-0 md:grid-cols-2 lg:grid-cols-3">
        {[...sorted.map((d) => ({ when: d.days, ...d })), ...PERIODIC.map((p) => ({ when: p.every, ...p }))].map((r) => (
          <li key={r.unit} className="flex flex-col gap-1.5 bg-surface p-4">
            <span className="flex items-baseline justify-between gap-3">
              <span className="font-mono text-base tabular-nums text-fg">{r.when}</span>
              <span className="rounded-md border border-line px-1.5 py-0.5 text-xs text-fg-muted">{OWNER_LABEL[r.owner]}</span>
            </span>
            <span className="text-sm font-semibold">{r.name}</span>
            {r.off && <span className="text-xs font-semibold text-warn">꺼짐 · {r.off}</span>}
            <span className="text-sm leading-[1.5] text-fg-muted">{r.text}</span>
            <PathText>{r.unit}</PathText>
            <PathText>{r.path}</PathText>
          </li>
        ))}
      </ul>
      <div className="grid gap-6 lg:grid-cols-2">
        <NodeList title="늘 떠 있는 서비스" items={ALWAYS_ON} />
        <NodeList title="이벤트로 도는 것" items={EVENTS} />
      </div>
      <p className="m-0 text-xs text-fg-subtle">출처 backend/deploy/, devlog/deploy/, harness/deploy/, studio/deploy/, scripts/deploy/, worker/deploy/, .github/workflows/</p>
    </Section>
  );
}

function NodeList({ title, items }: { title: string; items: Node[] }) {
  return (
    <div className="flex flex-col gap-2">
      <h3 className="m-0 text-sm font-semibold text-fg-muted">{title}</h3>
      <ul className="m-0 flex list-none flex-col gap-px overflow-hidden rounded-sm border border-line bg-line p-0">
        {items.map((n) => (
          <li key={n.name} className="flex flex-col gap-1 bg-surface px-4 py-3">
            <span className="text-sm font-semibold">{n.name}</span>
            <span className="text-sm leading-[1.5] text-fg-muted">{n.text}</span>
            <PathText>{n.path}</PathText>
          </li>
        ))}
      </ul>
    </div>
  );
}

type Box = { id: string; x: number; y: number; title: string; sub: string; text: string };
const W = 172;
const BH = 64;
const BOXES: Box[] = [
  { id: "browser", x: 24, y: 28, title: "브라우저", sub: "사용자", text: "화면을 열고, 영상은 presigned URL로 R2에 바로 올리고 받아요." },
  { id: "web", x: 262, y: 28, title: "화면 · Vercel", sub: "frontend/", text: "Next.js. main 푸시마다 Vercel이 배포해요. 상태는 폴링해요." },
  { id: "tunnel", x: 500, y: 28, title: "Cloudflare Tunnel", sub: "api.cutpick.co.kr", text: "포트를 열지 않고 운영 PC의 백엔드를 밖에 내놔요." },
  { id: "api", x: 738, y: 28, title: "FastAPI 백엔드", sub: "backend/", text: "프로젝트·작업 생성, 상태 조회, presigned URL 발급만 하는 가벼운 서버." },
  { id: "db", x: 738, y: 220, title: "PostgreSQL", sub: "editing_jobs = 큐", text: "작업 큐. 작업자는 백엔드 API로만 받아 가요(SKIP LOCKED, 리스)." },
  { id: "worker", x: 500, y: 220, title: "GPU 작업자", sub: "worker/", text: "전처리·분석·구성·렌더. HTTPS 폴링이라 작업자 PC 포트도 닫혀 있어요." },
  { id: "r2", x: 262, y: 220, title: "Cloudflare R2", sub: "cutpick-media", text: "원본·분석 JSON·결과 영상. projects/는 14일 뒤 지워져요." },
];

function EdgeLabel({ x, y, children, anchor = "middle" }: { x: number; y: number; children: string; anchor?: "middle" | "start" }) {
  return (
    <text x={x} y={y} textAnchor={anchor} paintOrder="stroke" strokeWidth="5" className="fill-fg-muted stroke-sunken text-[11px]">
      {children}
    </text>
  );
}

function Runtime() {
  const b = Object.fromEntries(BOXES.map((x) => [x.id, x])) as Record<string, Box>;
  const midY = (x: Box) => x.y + BH / 2;
  return (
    <Section title="서비스 런타임" text="고객이 쓰는 서비스가 실제로 도는 길. 오래 걸리는 일은 작업자가 하고, 백엔드는 큐와 주소만 다뤄요.">
      <div className="overflow-x-auto rounded-sm border border-line bg-sunken">
        <svg viewBox="0 0 940 312" role="img" aria-label="브라우저에서 화면, Cloudflare Tunnel, FastAPI 백엔드, PostgreSQL 큐로 가고, GPU 작업자가 백엔드를 폴링하며 R2와 미디어를 주고받는 흐름" className="block h-auto w-full min-w-[760px]">
          <defs>
            <marker id="rt-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M0 0L10 5L0 10z" className="fill-fg-muted" />
            </marker>
          </defs>
          <g className="stroke-fg-muted" strokeWidth="1.5" fill="none">
            <line x1={b.browser.x + W} y1={midY(b.browser)} x2={b.web.x - 4} y2={midY(b.web)} markerEnd="url(#rt-arrow)" />
            <line x1={b.web.x + W} y1={midY(b.web)} x2={b.tunnel.x - 4} y2={midY(b.tunnel)} markerEnd="url(#rt-arrow)" />
            <line x1={b.tunnel.x + W} y1={midY(b.tunnel)} x2={b.api.x - 4} y2={midY(b.api)} markerEnd="url(#rt-arrow)" />
            <line x1={b.api.x + W / 2} y1={b.api.y + BH} x2={b.db.x + W / 2} y2={b.db.y - 4} markerEnd="url(#rt-arrow)" markerStart="url(#rt-arrow)" />
            <path d={`M${b.worker.x + W / 2} ${b.worker.y} V150 H${b.api.x + 30} V${b.api.y + BH + 4}`} markerEnd="url(#rt-arrow)" />
            <line x1={b.worker.x - 4} y1={midY(b.worker)} x2={b.r2.x + W + 4} y2={midY(b.r2)} markerEnd="url(#rt-arrow)" markerStart="url(#rt-arrow)" />
            <path d={`M${b.browser.x + W / 2} ${b.browser.y + BH + 4} V${midY(b.r2)} H${b.r2.x - 4}`} markerEnd="url(#rt-arrow)" markerStart="url(#rt-arrow)" />
          </g>
          <EdgeLabel x={(b.browser.x + W + b.web.x) / 2} y={midY(b.web) - 10}>HTTPS</EdgeLabel>
          <EdgeLabel x={(b.web.x + W + b.tunnel.x) / 2} y={midY(b.web) - 10}>API · CORS</EdgeLabel>
          <EdgeLabel x={(b.tunnel.x + W + b.api.x) / 2} y={midY(b.web) - 10}>터널</EdgeLabel>
          <EdgeLabel x={b.api.x + W / 2 + 8} y={160} anchor="start">작업 큐</EdgeLabel>
          <EdgeLabel x={b.worker.x + W / 2 + 8} y={168} anchor="start">폴링 claim · heartbeat · complete</EdgeLabel>
          <EdgeLabel x={(b.r2.x + W + b.worker.x) / 2} y={midY(b.r2) - 10}>presigned</EdgeLabel>
          <EdgeLabel x={b.browser.x + W / 2 + 8} y={midY(b.r2) - 10} anchor="start">업로드 · 다운로드</EdgeLabel>
          {BOXES.map((x) => (
            <g key={x.id}>
              <rect x={x.x} y={x.y} width={W} height={BH} rx="8" className="fill-raised stroke-line-strong" strokeWidth="1" />
              <text x={x.x + 14} y={x.y + 27} className="fill-fg text-[14px] font-semibold">
                {x.title}
              </text>
              <text x={x.x + 14} y={x.y + 47} className="fill-fg-subtle font-mono text-[11px]">
                {x.sub}
              </text>
            </g>
          ))}
        </svg>
      </div>
      <dl className="m-0 grid grid-cols-1 gap-px overflow-hidden rounded-sm border border-line bg-line md:grid-cols-2 lg:grid-cols-4">
        {BOXES.map((x) => (
          <div key={x.id} className="flex flex-col gap-1 bg-surface px-4 py-3">
            <dt className="text-sm font-semibold">
              {x.title} <PathText>{x.sub}</PathText>
            </dt>
            <dd className="m-0 text-sm leading-[1.5] text-fg-muted">{x.text}</dd>
          </div>
        ))}
      </dl>
      <p className="m-0 text-xs text-fg-subtle">출처 docs/ARCHITECTURE.md 1·2절</p>
    </Section>
  );
}
