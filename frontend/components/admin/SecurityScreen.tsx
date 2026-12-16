"use client";

import { useState } from "react";
import Link from "next/link";
import {
  AdminFrame,
  AdminStatus,
  H1,
  H2,
  NUM,
  P,
  Segmented,
  TABLE,
  TABLE_BOX,
  TD,
  TH,
  kst,
  useAdminApi,
} from "@/components/admin/AdminFrame";
import type { Security, SecurityLevel } from "@/contracts/admin";

const HOURS: { key: number; label: string }[] = [
  { key: 1, label: "1시간" },
  { key: 24, label: "24시간" },
  { key: 72, label: "3일" },
  { key: 168, label: "7일" },
];

const LEVEL_LABEL: Record<SecurityLevel, string> = { high: "높음", warning: "경고", info: "정보" };
const LEVEL_STYLE: Record<SecurityLevel, string> = {
  high: "border-danger bg-danger-soft text-danger",
  warning: "border-accent-text bg-accent-soft text-accent-text",
  info: "border-line-strong text-fg-muted",
};

/** 막는 것은 사람이 Cloudflare에서 한다(설계 5장). 규칙마다 한 줄 안내. 모르는 규칙은 안내 없이 둔다. */
const BLOCK_HINT: Record<string, string> = {
  R1: "보안 → WAF의 IP 접근 규칙에 IP 대역(ip_prefix)을 차단으로 추가",
  R2: "보안 → WAF 사용자 지정 규칙에 IP 대역(ip_prefix) 조건을 넣어 차단하거나, 속도 제한 규칙 추가",
  R3: "보안 → WAF 사용자 지정 규칙에 IP 대역(ip_prefix) 또는 탐색 경로 조건을 넣어 차단",
  R4: "보안 → WAF의 IP 접근 규칙에 IP 대역(ip_prefix)을 차단으로 추가. 작업자 경로면 작업자 토큰 설정부터 확인",
  R5: "보안 → WAF의 IP 접근 규칙에 IP 대역(ip_prefix)을 차단으로 추가하고, 관리자 계정(ADMIN_EMAILS)·감사 로그 점검",
  R6: "보안 → WAF 사용자 지정 규칙에 User-Agent 조건이나 IP 대역(ip_prefix)을 넣어 차단",
};

/** 등급은 색과 글자를 함께 보인다. */
function LevelBadge({ level }: { level: SecurityLevel }) {
  return (
    <span className={`inline-flex rounded-sm border px-1.5 py-0.5 text-xs font-semibold ${LEVEL_STYLE[level]}`}>{LEVEL_LABEL[level]}</span>
  );
}

/** /admin/security: 숫자 규칙 감지 결과(설계 5장). 감지와 표시만 하고 막지 않는다. */
export function SecurityScreen() {
  const [hours, setHours] = useState(24);
  const load = useAdminApi<Security>(`/api/v1/admin/security?hours=${hours}`);
  if (load.kind === "denied" || load.kind === "error")
    return (
      <AdminFrame current="/admin/security">
        <AdminStatus load={load} />
      </AdminFrame>
    );

  return (
    <AdminFrame current="/admin/security">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <h1 className={H1}>접근 감지</h1>
        <Segmented label="시간 창" options={HOURS} value={hours} onChange={setHours} />
      </div>
      <p className="m-0 text-sm text-fg-muted">
        숫자 규칙으로 찾아 보여 주기만 하고 막지는 않아요. 막으려면 규칙 표의 안내대로 Cloudflare 대시보드에 직접 넣어 주세요.
      </p>
      {load.kind !== "ok" ? <AdminStatus load={load} /> : <Findings data={load.data} />}
    </AdminFrame>
  );
}

function Findings({ data }: { data: Security }) {
  const ruleName = new Map(data.rules.map((r) => [r.id, r.name]));
  const noKey = data.findings.some((f) => f.ip_hash === null);
  return (
    <>
      <dl className="m-0 grid grid-cols-3 gap-px overflow-hidden rounded-sm border border-line bg-line md:max-w-[600px]">
        {(["high", "warning", "info"] as const).map((l) => (
          <div key={l} className="flex flex-col gap-1 bg-surface px-4 py-3">
            <dt>
              <LevelBadge level={l} />
            </dt>
            <dd className={`m-0 font-mono text-[22px] tabular-nums ${l === "high" && data.counts.high > 0 ? "text-danger" : ""}`}>
              {data.counts[l]}건
            </dd>
          </div>
        ))}
      </dl>

      <section className="flex flex-col gap-3">
        <h2 className={H2}>감지 목록</h2>
        {data.truncated && (
          <p className="m-0 text-sm text-fg-muted">요청이 많아 이 시간 창의 최근 20만 줄만 보고 판정했어요. 더 오래된 요청은 빠졌어요.</p>
        )}
        {data.findings.length === 0 ? (
          <p className={P}>이 시간 창에 걸린 접근이 없어요.</p>
        ) : (
          <>
            {noKey && (
              <p className="m-0 text-sm text-fg-muted">IP 키가 아직 없어 상세를 볼 수 없는 행이 있어요(서버 설정 ACCESS_LOG_IP_KEY가 비어 있던 동안의 기록).</p>
            )}
            <div className={TABLE_BOX}>
              <table className={TABLE}>
                <caption className="sr-only">감지된 접근. 상세 열에서 그 IP의 최근 요청을 볼 수 있어요.</caption>
                <thead>
                  <tr>
                    {["등급", "상세", "규칙", "IP 대역", "국가", "처음", "마지막"].map((h) => (
                      <th key={h} scope="col" className={TH}>{h}</th>
                    ))}
                    <th scope="col" className={`${TH} text-right`}>횟수</th>
                    {["예시 경로", "UA"].map((h) => (
                      <th key={h} scope="col" className={TH}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.findings.map((f, i) => (
                    <tr key={`${f.rule}|${f.ip_hash ?? f.ip_prefix}|${f.first_at}|${i}`} className="hover:bg-raised">
                      <td className={TD}><LevelBadge level={f.level} /></td>
                      <td className={TD}>
                        {f.ip_hash ? (
                          <Link href={`/admin/security/ip/${encodeURIComponent(f.ip_hash)}`} className="font-semibold text-accent-text">
                            요청 보기
                          </Link>
                        ) : (
                          <span className="text-fg-subtle" title="IP 키가 아직 없어 상세를 볼 수 없어요">상세 없음</span>
                        )}
                      </td>
                      <td className={TD}>
                        <span className="font-mono">{f.rule}</span> {ruleName.get(f.rule) ?? ""}
                      </td>
                      <td className={`${TD} font-mono`}>{f.ip_prefix ?? "-"}</td>
                      <td className={TD}>{f.country ?? "-"}</td>
                      <td className={`${TD} font-mono tabular-nums`}>{kst(f.first_at)}</td>
                      <td className={`${TD} font-mono tabular-nums`}>{kst(f.last_at)}</td>
                      <td className={`${TD} ${NUM}`}>{f.count}</td>
                      <td className={`${TD} font-mono text-xs`}>
                        {f.sample_paths.length === 0
                          ? "-"
                          : f.sample_paths.map((p) => (
                              <div key={p} title={p} className="max-w-[260px] truncate">{p}</div>
                            ))}
                      </td>
                      <td className={`${TD} text-xs`}>
                        <div title={f.ua ?? undefined} className="max-w-[180px] truncate">{f.ua === null ? "-" : f.ua || "(빈 값)"}</div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>

      <section className="flex flex-col gap-3">
        <h2 className={H2}>규칙</h2>
        <div className={TABLE_BOX}>
          <table className={TABLE}>
            <caption className="sr-only">감지 규칙과 Cloudflare에서 막는 법</caption>
            <thead>
              <tr>
                {["규칙", "기본 등급", "조건", "Cloudflare에서 막는 법"].map((h) => (
                  <th key={h} scope="col" className={TH}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.rules.map((r) => (
                <tr key={r.id}>
                  <th scope="row" className={`${TD} text-left font-semibold`}>
                    <span className="font-mono">{r.id}</span> {r.name}
                  </th>
                  <td className={TD}><LevelBadge level={r.level} /></td>
                  <td className={`${TD} text-fg-muted`}><div className="min-w-[240px] whitespace-normal">{r.condition}</div></td>
                  <td className={`${TD} text-fg-muted`}><div className="min-w-[240px] whitespace-normal">{BLOCK_HINT[r.id] ?? "-"}</div></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
