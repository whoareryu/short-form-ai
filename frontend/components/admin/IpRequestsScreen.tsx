"use client";

import Link from "next/link";
import { AdminFrame, AdminStatus, H1, P, TABLE, TABLE_BOX, TD, TH, NUM, kst, useAdminApi } from "@/components/admin/AdminFrame";
import type { IpRequests } from "@/contracts/admin";

const SOURCE: Record<string, string> = { api: "API", beacon: "화면 방문" };

/** /admin/security/ip/[hash]: 한 ip_hash의 최근 요청 100건. 원문 IP는 서버에도 없다. */
export function IpRequestsScreen({ hash }: { hash: string }) {
  const load = useAdminApi<IpRequests>(`/api/v1/admin/security/ip/${encodeURIComponent(hash)}`);
  return (
    <AdminFrame current="/admin/security">
      <Link href="/admin/security" className="text-sm font-semibold text-fg-muted hover:text-fg">
        ← 접근 감지로
      </Link>
      {load.kind !== "ok" ? (
        <AdminStatus load={load} />
      ) : (
        <>
          <div className="flex flex-col gap-2">
            <h1 className={H1}>IP 요청 기록</h1>
            <p className="m-0 break-all font-mono text-sm text-fg-muted">ip_hash {load.data.ip_hash}</p>
          </div>
          {load.data.rows.length === 0 ? (
            <p className={P}>남은 요청 기록이 없어요(90일이 지나 지워졌을 수 있어요).</p>
          ) : (
            <>
              <p className="m-0 text-sm text-fg-muted">최근 {load.data.rows.length}건, 시각은 한국 시간이에요.</p>
              <div className={TABLE_BOX}>
                <table className={TABLE}>
                  <caption className="sr-only">이 IP의 최근 요청</caption>
                  <thead>
                    <tr>
                      {["시각", "종류", "방식", "경로"].map((h) => (
                        <th key={h} scope="col" className={TH}>{h}</th>
                      ))}
                      <th scope="col" className={`${TH} text-right`}>상태</th>
                      {["이벤트", "국가", "UA"].map((h) => (
                        <th key={h} scope="col" className={TH}>{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {load.data.rows.map((r, i) => (
                      <tr key={`${r.at}|${i}`}>
                        <td className={`${TD} font-mono tabular-nums`}>{kst(r.at)}</td>
                        <td className={TD}>{SOURCE[r.source] ?? r.source}</td>
                        <td className={`${TD} font-mono`}>{r.method}</td>
                        <td className={`${TD} font-mono text-xs`}>
                          <div title={r.path} className="max-w-[320px] truncate">{r.path}</div>
                        </td>
                        <td className={`${TD} ${NUM} ${r.status >= 400 ? "text-danger" : ""}`}>{r.status}</td>
                        <td className={`${TD} font-mono text-xs`}>{r.event ?? "-"}</td>
                        <td className={TD}>{r.country ?? "-"}</td>
                        <td className={`${TD} text-xs`}>
                          <div title={r.ua ?? undefined} className="max-w-[260px] truncate">{r.ua === null ? "-" : r.ua || "(빈 값)"}</div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </>
      )}
    </AdminFrame>
  );
}
