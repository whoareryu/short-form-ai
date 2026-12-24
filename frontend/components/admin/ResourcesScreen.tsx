"use client";

import { useEffect, useState, type ReactNode } from "react";
import { AdminFrame, AdminStatus, BUTTON, H1, H2, kst, TABLE, TABLE_BOX, TD, TH, useAdminApi } from "@/components/admin/AdminFrame";
import {
  ADMIN_ONLY,
  type AdminMe,
  type FixedLimit,
  type GraphUsageMetrics,
  type InstagramResource,
  type IpCount,
  type IpTrafficResource,
  type LlmResource,
  type QueueResource,
  type ResourceSection,
  type Resources,
  type SecurityLevel,
  type ServerResource,
  type StorageResource,
  type WorkerResource,
} from "@/contracts/admin";
import { api, ApiError } from "@/lib/api";

const PATH = "/api/v1/admin/resources";
const AUTO_MS = 30_000;
const TOKEN_WARN_DAYS = 14;

/** /admin/resources: 서버·작업자·대기열·저장소·API 할당량·IP 요청을 열 때마다 새로 읽는다. 항목마다 실패해도 나머지는 그린다. */
export function ResourcesScreen() {
  const me = useAdminApi<AdminMe>("/api/v1/admin/me");
  return (
    <AdminFrame current="/admin/resources">
      <AdminStatus load={me} />
      {me.kind === "ok" && <Live />}
    </AdminFrame>
  );
}

type Load = { tick: number; data: Resources | null; failed: "denied" | "error" | null };

/** 관리자 판정(/me) 뒤에만 그려져 리소스를 부른다. 다시 읽는 동안 이전 값을 그대로 보여 준다. */
function Live() {
  const [tick, setTick] = useState(0);
  const [auto, setAuto] = useState(false);
  const [load, setLoad] = useState<Load>({ tick: -1, data: null, failed: null });
  useEffect(() => {
    let alive = true;
    api<Resources>(PATH).then(
      (data) => alive && setLoad({ tick, data, failed: null }),
      (e) => alive && setLoad((prev) => ({ tick, data: prev.data, failed: e instanceof ApiError && e.error === ADMIN_ONLY ? "denied" : "error" })),
    );
    return () => {
      alive = false;
    };
  }, [tick]);
  useEffect(() => {
    if (!auto) return;
    const id = setInterval(() => setTick((t) => t + 1), AUTO_MS);
    return () => clearInterval(id);
  }, [auto]);
  const busy = load.tick !== tick;
  const reload = () => setTick((t) => t + 1);

  if (load.failed === "denied") return <AdminStatus load={{ kind: "denied" }} />;
  return (
    <>
      <header className="flex flex-col gap-4">
        <h1 className={H1}>리소스·할당량</h1>
        <div className="flex flex-wrap items-center gap-3">
          <span className="inline-flex items-center gap-2 rounded-md border border-line px-2.5 py-1 text-xs font-semibold text-fg-muted">
            <span aria-hidden="true" className={`size-2 rounded-full ${busy ? "bg-fg-subtle" : "bg-accent"}`} />
            실시간 · 열 때마다 새로 읽음
          </span>
          <span className="font-mono text-xs text-fg-subtle" aria-live="polite">
            {busy ? "읽는 중…" : load.data ? `${kst(load.data.generated_at)} 기준` : ""}
          </span>
          <span className="flex gap-2 md:ml-auto">
            <button type="button" onClick={reload} disabled={busy} className={BUTTON}>
              다시 불러오기
            </button>
            <button type="button" aria-pressed={auto} onClick={() => setAuto((a) => !a)} className={`${BUTTON} ${auto ? "border-accent text-fg" : ""}`}>
              30초마다 {auto ? "켜짐" : "꺼짐"}
            </button>
          </span>
        </div>
        {load.failed === "error" && (
          <p role="alert" className="m-0 text-sm text-danger">
            불러오지 못했어요. {load.data ? "아래는 이전에 읽은 값이에요. " : ""}다시 불러오기를 눌러 주세요.
          </p>
        )}
      </header>
      {!load.data ? (
        load.failed ? null : <div aria-busy="true" aria-label="불러오는 중" className="h-40 rounded-sm bg-raised" />
      ) : (
        <Body r={load.data} onReload={reload} />
      )}
    </>
  );
}

function Body({ r, onReload }: { r: Resources; onReload: () => void }) {
  return (
    <>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Panel title="서버 리소스" section={r.server} onReload={onReload}>
          {(d) => <Server d={d} />}
        </Panel>
        <Panel title="GPU 작업자" section={r.worker} onReload={onReload}>
          {(d) => <Worker d={d} />}
        </Panel>
        <Panel title="작업 대기열" section={r.queue} onReload={onReload}>
          {(d) => <Queue d={d} />}
        </Panel>
        <Panel title="저장소 R2" section={r.storage} onReload={onReload}>
          {(d) => <Storage d={d} />}
        </Panel>
      </div>
      <Block title="API 할당량" text="외부 서비스마다 남은 여유. 금액은 작업자가 알린 claude 비용 합이에요.">
        <div className="grid items-start gap-6 lg:grid-cols-2">
          <Panel title="LLM 비용" section={r.llm} onReload={onReload}>
            {(d) => <Llm d={d} />}
          </Panel>
          <Panel title="인스타그램 그래프 API" section={r.instagram} onReload={onReload}>
            {(d) => <Instagram d={d} />}
          </Panel>
        </div>
        <Fixed rows={r.fixed_limits} />
      </Block>
      <Block title="IP 기준 요청 한도" text="해시한 IP별 요청 수와 감지 규칙. 막는 것은 Cloudflare에서 사람이 해요.">
        <Section section={r.ip_traffic} onReload={onReload}>
          {(d) => <IpTraffic d={d} />}
        </Section>
      </Block>
    </>
  );
}

// ---------- 공용 조각 ----------

function Block({ title, text, children }: { title: string; text: string; children: ReactNode }) {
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

function Panel<T>({ title, section, onReload, children }: { title: string; section: ResourceSection<T>; onReload: () => void; children: (d: T) => ReactNode }) {
  return (
    <section className="flex min-w-0 flex-col gap-4 rounded-sm border border-line bg-surface p-4 md:p-5">
      <h3 className="m-0 font-head text-[18px] font-semibold tracking-[-0.01em]">{title}</h3>
      <Section section={section} onReload={onReload}>
        {children}
      </Section>
    </section>
  );
}

/** {data, error}: data가 없으면 이유를 보여 준다. "측정 중"이면 잠시 뒤 다시 읽으면 나온다. */
function Section<T>({ section, onReload, children }: { section: ResourceSection<T>; onReload: () => void; children: (d: T) => ReactNode }) {
  if (section.data !== null) return <>{children(section.data)}</>;
  const measuring = section.error?.startsWith("측정 중") ?? false;
  return (
    <div className={`flex flex-col items-start gap-3 rounded-sm border border-dashed p-4 ${measuring ? "border-line-strong" : "border-warn bg-warn-soft"}`}>
      <p className={`m-0 text-sm leading-[1.6] ${measuring ? "text-fg-muted" : "text-warn"}`}>{section.error ?? "값을 받지 못했어요."}</p>
      {measuring && (
        <button type="button" onClick={onReload} className={BUTTON}>
          잠시 뒤 다시 불러오기
        </button>
      )}
    </div>
  );
}

/** 막대 하나: 80% 이상 경고색, 95% 이상 위험색. 아니면 강조 노랑(진행 표시). */
function Meter({ label, percent, value, note, warn }: { label: string; percent: number; value: string; note?: string; warn?: boolean }) {
  const p = Math.max(0, Math.min(100, percent));
  const tone = p >= 95 ? "bg-danger" : warn || p >= 80 ? "bg-warn" : "bg-accent";
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-baseline justify-between gap-3">
        <span className="text-sm font-semibold">{label}</span>
        <span className="font-mono text-sm tabular-nums">{value}</span>
      </div>
      <div role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(p)} className="h-2.5 overflow-hidden rounded-[3px] bg-white/10">
        <div className={`h-full rounded-[3px] ${tone}`} style={{ width: `${p}%` }} />
      </div>
      {note && <span className="text-xs text-fg-subtle">{note}</span>}
    </div>
  );
}

function Stat({ k, v }: { k: string; v: ReactNode }) {
  return (
    <div className="flex flex-col gap-1 bg-surface px-4 py-3">
      <dt className="text-xs font-semibold text-fg-subtle">{k}</dt>
      <dd className="m-0 font-mono text-[20px] tabular-nums">{v}</dd>
    </div>
  );
}

/** 바이트 → 10진 단위(R2 무료 10GB와 같은 기준). */
function bytes(n: number): string {
  if (n >= 1e12) return `${(n / 1e12).toFixed(2)}TB`;
  if (n >= 1e9) return `${(n / 1e9).toFixed(n >= 1e10 ? 1 : 2)}GB`;
  if (n >= 1e6) return `${Math.round(n / 1e6)}MB`;
  if (n >= 1e3) return `${Math.round(n / 1e3)}KB`;
  return `${n}B`;
}

/** 초 → "40초" / "12분" / "3시간 20분" / "4일 6시간". */
function span(sec: number | null): string {
  if (sec === null) return "-";
  if (sec < 60) return `${Math.round(sec)}초`;
  if (sec < 3600) return `${Math.round(sec / 60)}분`;
  if (sec < 86400) return `${Math.floor(sec / 3600)}시간 ${Math.round((sec % 3600) / 60)}분`;
  return `${Math.floor(sec / 86400)}일 ${Math.round((sec % 86400) / 3600)}시간`;
}

function ago(iso: string | null): string {
  if (!iso) return "기록 없음";
  return `${kst(iso)} (${span(Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000))} 전)`;
}

const pct = (v: number) => `${v.toFixed(v < 10 ? 1 : 0)}%`;
const usd = (v: number) => `$${v.toFixed(v < 1 ? 4 : 2)}`;

// ---------- 항목 ----------

const DISK_LABEL: Record<string, string> = { root: "디스크 · 데이터", backups: "디스크 · 백업" };

function Server({ d }: { d: ServerResource }) {
  return (
    <>
      <div className="flex flex-col gap-4">
        <Meter label="CPU" percent={d.cpu_percent} value={pct(d.cpu_percent)} note={`코어 ${d.cpu_cores}개${d.load_avg_1m === null ? "" : ` · 1분 부하 ${d.load_avg_1m.toFixed(2)}`}`} />
        <Meter label="메모리" percent={d.memory.percent} value={pct(d.memory.percent)} note={`${bytes(d.memory.used_bytes)} / ${bytes(d.memory.total_bytes)}`} />
        {d.disks.map((k) => (
          <Meter key={k.label} label={DISK_LABEL[k.label] ?? `디스크 · ${k.label}`} percent={k.usage.percent} value={pct(k.usage.percent)} note={`${bytes(k.usage.used_bytes)} / ${bytes(k.usage.total_bytes)} · ${k.path}`} />
        ))}
      </div>
      <dl className="m-0 grid grid-cols-2 gap-px overflow-hidden rounded-sm border border-line bg-line">
        <Stat k="가동 시간" v={span(d.uptime_seconds)} />
        <Stat k="켜진 시각" v={<span className="text-sm">{kst(d.boot_time)}</span>} />
      </dl>
      <p className="m-0 text-xs leading-[1.5] text-fg-subtle">
        {d.scope === "container" ? "컨테이너 안에서 읽은 값" : "호스트 값"} · {d.scope_note}
      </p>
    </>
  );
}

const WORKER_STATE: Record<WorkerResource["state"], { label: string; style: string }> = {
  busy: { label: "처리 중", style: "bg-accent-soft text-accent-text" },
  recent: { label: "최근 연결", style: "bg-raised text-fg" },
  unknown: { label: "흔적 없음", style: "bg-warn-soft text-warn" },
};

function Worker({ d }: { d: WorkerResource }) {
  const s = WORKER_STATE[d.state];
  const a = d.activity;
  return (
    <>
      <div className="flex flex-col gap-2">
        <span className={`self-start rounded-md px-2.5 py-1 text-sm font-semibold ${s.style}`}>{s.label}</span>
        <span className="text-sm text-fg-muted">마지막 연결 {ago(d.last_seen_at)}</span>
        <span className="text-xs text-fg-subtle">최근 {span(d.alive_window_seconds)} 안의 흔적으로 판단해요.</span>
      </div>
      <dl className="m-0 grid grid-cols-2 gap-px overflow-hidden rounded-sm border border-line bg-line">
        <Stat k="처리 중 작업" v={a.running_jobs} />
        <Stat k="살아 있는 리스" v={a.live_leases} />
      </dl>
      <ul className="m-0 flex list-none flex-col gap-1 p-0 text-xs text-fg-muted">
        <li>받음 {ago(a.last_claimed_at)}</li>
        <li>살아 있음 신호 {ago(a.last_heartbeat_at)}</li>
        <li>끝냄 {ago(a.last_finished_at)}</li>
        <li className="break-all font-mono">작업자 {a.worker_ids.length ? a.worker_ids.join(", ") : "-"}</li>
      </ul>
      <div className="flex flex-col gap-1 border-t border-line pt-3">
        <span className="text-sm font-semibold">
          GPU 사용률 <span className="font-mono text-fg-subtle">-</span>
        </span>
        <span className="text-xs leading-[1.5] text-fg-subtle">{d.gpu_reason}</span>
      </div>
    </>
  );
}

const QUEUE_ORDER: { key: string; label: string; fill: string }[] = [
  { key: "queued", label: "대기", fill: "bg-accent" },
  { key: "running", label: "처리 중", fill: "bg-white/60" },
  { key: "succeeded", label: "성공", fill: "bg-white/20" },
  { key: "failed", label: "실패", fill: "bg-danger" },
];

function Queue({ d }: { d: QueueResource }) {
  const total = QUEUE_ORDER.reduce((n, q) => n + (d.counts[q.key] ?? 0), 0);
  return (
    <>
      <div role="img" aria-label={QUEUE_ORDER.map((q) => `${q.label} ${d.counts[q.key] ?? 0}`).join(", ")} className="flex h-6 gap-0.5 overflow-hidden rounded-[3px] bg-white/5">
        {total > 0 &&
          QUEUE_ORDER.filter((q) => (d.counts[q.key] ?? 0) > 0).map((q) => (
            <span key={q.key} title={`${q.label} ${d.counts[q.key]}`} className={q.fill} style={{ flexGrow: d.counts[q.key], flexBasis: 0, minWidth: 4 }} />
          ))}
      </div>
      <dl className="m-0 grid grid-cols-2 gap-px overflow-hidden rounded-sm border border-line bg-line sm:grid-cols-4">
        {QUEUE_ORDER.map((q) => (
          <div key={q.key} className="flex flex-col gap-1 bg-surface px-3 py-2.5">
            <dt className="flex items-center gap-1.5 text-xs font-semibold text-fg-subtle">
              <span aria-hidden="true" className={`size-2.5 rounded-[2px] ${q.fill}`} />
              {q.label}
            </dt>
            <dd className="m-0 font-mono text-[18px] tabular-nums">{d.counts[q.key] ?? 0}</dd>
          </div>
        ))}
      </dl>
      <p className="m-0 text-sm text-fg-muted">
        가장 오래 기다린 작업 <span className="font-mono text-fg">{d.oldest_wait_seconds === null ? "없음" : span(d.oldest_wait_seconds)}</span>
      </p>
    </>
  );
}

function Storage({ d }: { d: StorageResource }) {
  const max = Math.max(1, ...d.top_prefixes.map((p) => p.bytes));
  return (
    <>
      <Meter label="무료 용량 대비" percent={d.free_limit_percent} value={`${bytes(d.bytes)} / ${bytes(d.free_limit_bytes)}`} note={`${pct(d.free_limit_percent)} · 객체 ${d.objects.toLocaleString("ko-KR")}개`} />
      <div className="flex flex-col gap-2">
        <span className="text-xs font-semibold text-fg-subtle">접두사별 상위</span>
        {d.top_prefixes.length === 0 && <span className="text-sm text-fg-muted">객체가 없어요.</span>}
        {d.top_prefixes.map((p) => (
          <div key={p.prefix} className="grid grid-cols-[minmax(0,7rem)_minmax(0,1fr)_auto] items-center gap-2">
            <span className="truncate font-mono text-xs text-fg-muted" title={p.prefix}>
              {p.prefix}
            </span>
            <span className="h-2 rounded-[2px] bg-white/25" style={{ width: `${Math.max(2, (p.bytes / max) * 100)}%` }} />
            <span className="font-mono text-xs tabular-nums">{bytes(p.bytes)}</span>
          </div>
        ))}
      </div>
      <p className="m-0 text-xs text-fg-subtle">
        센 시각 {kst(d.measured_at)}(5분 동안 다시 세지 않아요){d.truncated ? " · 목록 상한에 걸려 일부만 셌어요" : ""}
      </p>
    </>
  );
}

function Llm({ d }: { d: LlmResource }) {
  return (
    <>
      <dl className="m-0 grid grid-cols-2 gap-px overflow-hidden rounded-sm border border-line bg-line">
        <Stat k="이번 달" v={usd(d.month_usd)} />
        <Stat k="오늘" v={usd(d.today_usd)} />
      </dl>
      {d.monthly_limit_usd !== null && d.month_percent !== null ? (
        <Meter label="월 한도 대비" percent={d.month_percent} value={`${usd(d.month_usd)} / ${usd(d.monthly_limit_usd)}`} note={pct(d.month_percent)} />
      ) : (
        <p className="m-0 text-xs text-fg-subtle">월 한도가 설정되지 않았어요(LLM_MONTHLY_BUDGET_USD).</p>
      )}
      <p className="m-0 text-xs text-fg-subtle">
        {kst(d.month_since)}부터 작업 {d.month_jobs}건{d.month_unreported_jobs ? ` · 비용을 알리지 않은 작업 ${d.month_unreported_jobs}건` : ""}
      </p>
    </>
  );
}

function UsageMeters({ title, m }: { title: string; m: GraphUsageMetrics }) {
  const rows: [string, number | null][] = [
    ["호출 수", m.call_count],
    ["CPU 시간", m.total_cputime],
    ["처리 시간", m.total_time],
  ];
  return (
    <div className="flex flex-col gap-3">
      <span className="text-xs font-semibold text-fg-subtle">{title}</span>
      {rows.map(([k, v]) =>
        v === null ? (
          <span key={k} className="text-sm text-fg-muted">
            {k} 값 없음
          </span>
        ) : (
          <Meter key={k} label={k} percent={v} value={`${v}%`} />
        ),
      )}
      {m.estimated_time_to_regain_access ? <span className="text-xs text-warn">다시 쓸 수 있을 때까지 약 {m.estimated_time_to_regain_access}분</span> : null}
    </div>
  );
}

function Instagram({ d }: { d: InstagramResource }) {
  const left = d.token_days_left;
  return (
    <>
      {d.usage ? (
        <>
          {d.usage.app && <UsageMeters title="앱 사용률" m={d.usage.app} />}
          {d.usage.business.map((b, i) => (
            <UsageMeters key={`${b.type}-${i}`} title={`비즈니스 사용률${b.type ? ` · ${b.type}` : ""}`} m={b} />
          ))}
          {!d.usage.app && d.usage.business.length === 0 && <p className="m-0 text-sm text-fg-muted">사용량 머리말이 오지 않았어요(거의 쓰지 않았다는 뜻일 수 있어요).</p>}
          <span className="text-xs text-fg-subtle">부른 시각 {kst(d.usage.measured_at)}(1분 캐시)</span>
        </>
      ) : (
        <p className="m-0 rounded-sm border border-dashed border-warn bg-warn-soft p-3 text-sm text-warn">{d.usage_error ?? "사용량을 읽지 못했어요."}</p>
      )}
      <div className="border-t border-line pt-4">
        {left === null ? (
          <p className="m-0 text-sm text-fg-muted">{d.token_note ?? "토큰 발급일을 몰라요."}</p>
        ) : (
          <Meter
            label="토큰 교체까지"
            percent={(Math.max(0, left) / d.token_life_days) * 100}
            value={`${left}일 남음`}
            warn={left <= TOKEN_WARN_DAYS}
            note={`${d.token_life_days}일 주기 · 발급 ${d.token_issued ?? "-"} · ${d.token_age_days ?? "-"}일 지남${left <= TOKEN_WARN_DAYS ? " · 곧 교체해야 해요" : ""}`}
          />
        )}
      </div>
    </>
  );
}

function limitText(l: FixedLimit): string {
  if (l.unit === "bytes") return bytes(l.limit);
  if (l.unit === "requests") return `${l.limit >= 1e4 ? `${(l.limit / 1e4).toLocaleString("ko-KR")}만` : l.limit.toLocaleString("ko-KR")} 회`;
  return `${l.limit.toLocaleString("ko-KR")} ${l.unit}`;
}

function Fixed({ rows }: { rows: FixedLimit[] }) {
  return (
    <div className="flex flex-col gap-2">
      <h3 className="m-0 text-sm font-semibold text-fg-muted">고정 한도(요금 문서 기준)</h3>
      <div className={TABLE_BOX}>
        <table className={TABLE}>
          <caption className="sr-only">서비스별 고정 한도와 출처</caption>
          <thead>
            <tr>
              {["서비스", "항목", "한도", "출처"].map((h) => (
                <th key={h} scope="col" className={`${TH} ${h === "한도" ? "text-right" : ""}`}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((l) => (
              <tr key={`${l.service}-${l.item}`}>
                <td className={TD}>{l.service}</td>
                <td className={TD}>{l.item}</td>
                <td className={`${TD} text-right font-mono tabular-nums`}>{limitText(l)}</td>
                <td className={TD}>
                  <a href={l.source} target="_blank" rel="noreferrer" className="text-fg-muted underline underline-offset-2 hover:text-fg">
                    요금 문서
                  </a>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

const LEVEL_LABEL: Record<SecurityLevel, string> = { high: "높음", warning: "경고", info: "정보" };
const LEVEL_STYLE: Record<SecurityLevel, string> = {
  high: "border-danger bg-danger-soft text-danger",
  warning: "border-warn bg-warn-soft text-warn",
  info: "border-line-strong text-fg-muted",
};

function IpBars({ title, rows, threshold }: { title: string; rows: IpCount[]; threshold?: { requests: number; label: string } }) {
  const max = Math.max(1, threshold?.requests ?? 0, ...rows.map((r) => r.requests));
  return (
    <div className="flex min-w-0 flex-col gap-2 rounded-sm border border-line bg-surface p-4">
      <h3 className="m-0 text-sm font-semibold">{title}</h3>
      {rows.length === 0 && <p className="m-0 text-sm text-fg-muted">요청이 없어요.</p>}
      <div className="relative flex flex-col gap-2">
        {threshold && rows.length > 0 && (
          <span aria-hidden="true" className="pointer-events-none absolute inset-y-0 border-l border-dashed border-warn" style={{ left: `calc(9.5rem + (100% - 9.5rem - 3rem) * ${threshold.requests / max})` }} />
        )}
        {rows.map((r, i) => (
          <div key={`${r.ip_hash}-${i}`} className="grid grid-cols-[9rem_minmax(0,1fr)_2.5rem] items-center gap-x-2">
            <span className="flex min-w-0 flex-col leading-tight">
              <span className="truncate font-mono text-xs text-fg">{r.ip_hash ? r.ip_hash.slice(0, 8) : "해시 없음"}</span>
              <span className="truncate font-mono text-[11px] text-fg-subtle">{r.ip_prefix ?? "-"}</span>
            </span>
            <span className={`h-2.5 rounded-[2px] ${threshold && r.requests >= threshold.requests ? "bg-warn" : "bg-white/30"}`} style={{ width: `${Math.max(1.5, (r.requests / max) * 100)}%` }} />
            <span className="text-right font-mono text-xs tabular-nums">{r.requests.toLocaleString("ko-KR")}</span>
          </div>
        ))}
      </div>
      {threshold && <span className="text-xs text-warn">점선: {threshold.label}</span>}
    </div>
  );
}

function IpTraffic({ d }: { d: IpTrafficResource }) {
  const lim = d.request_limit;
  const win = span(lim.window_seconds);
  return (
    <>
      <p className="m-0 text-sm text-fg-muted">
        감지 문턱 <span className="font-semibold text-fg">{lim.rule}</span>: 한 IP가 <span className="font-mono text-fg">{win}</span>에{" "}
        <span className="font-mono text-fg">{lim.requests.toLocaleString("ko-KR")}건</span> 넘게 요청하면 높음이에요. 1시간 합계는 이보다 넉넉하게 봐야 해요.
      </p>
      <div className="grid gap-4 lg:grid-cols-2">
        <IpBars title="최근 1시간 상위 IP" rows={d.top_1h} threshold={{ requests: lim.requests, label: `${lim.rule} 문턱(${win}에 ${lim.requests}건)` }} />
        <IpBars title="최근 24시간 상위 IP" rows={d.top_24h} />
      </div>
      <div className={TABLE_BOX}>
        <table className={TABLE}>
          <caption className="sr-only">감지 규칙 R1~R6</caption>
          <thead>
            <tr>
              {["규칙", "이름", "등급", "조건"].map((h) => (
                <th key={h} scope="col" className={TH}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {d.rules.map((r) => (
              <tr key={r.id}>
                <th scope="row" className={`${TD} text-left font-mono font-semibold`}>{r.id}</th>
                <td className={TD}>{r.name}</td>
                <td className={TD}>
                  <span className={`inline-flex rounded-sm border px-1.5 py-0.5 text-xs font-semibold ${LEVEL_STYLE[r.level]}`}>{LEVEL_LABEL[r.level]}</span>
                </td>
                <td className={`${TD} min-w-[240px] whitespace-normal text-fg-muted`}>{r.condition}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="m-0 rounded-sm border border-line bg-surface p-4 text-sm leading-[1.6] text-fg-muted">
        <span className="font-semibold text-fg">Cloudflare 속도 제한</span> · {d.cloudflare_rate_limit}
      </p>
    </>
  );
}
