"use client";

import { useState, type FormEvent } from "react";
import {
  AdminFrame,
  AdminStatus,
  BUTTON,
  H1,
  H2,
  P,
  size,
  TABLE,
  TABLE_BOX,
  TD,
  TH,
  kst,
  useAdminApi,
} from "@/components/admin/AdminFrame";
import type { CustomerDetail, RevealedEmail, RevealEmailRequest } from "@/contracts/admin";
import { api } from "@/lib/api";
import { shortId } from "@/lib/format";

const KIND: Record<string, string> = {
  video: "영상",
  photo: "사진",
  travel: "여행일지",
  travel_video: "여행일지(영상)",
  vlog: "브이로그",
};

/** /admin/users/[id]: 한 사용자의 집계와 프로젝트 상태. 파일 이름·자막·요청문·미리보기는 없다. */
export function CustomerDetailScreen({ id }: { id: string }) {
  const load = useAdminApi<CustomerDetail>(`/api/v1/admin/users/${encodeURIComponent(id)}`);
  if (load.kind !== "ok")
    return (
      <AdminFrame current="/admin/users">
        <AdminStatus load={load} />
      </AdminFrame>
    );
  const { customer: c, projects } = load.data;
  const facts: [string, string][] = [
    ["제공자", c.provider],
    ["가입", kst(c.created_at)],
    ["최근 로그인", kst(c.last_login_at)],
    ["최근 활동", kst(c.last_active_at)],
    ["프로젝트", `${c.stats.projects}개 (영상 ${c.stats.video_projects} · 사진 ${c.stats.photo_projects})`],
    ["완료 · 실패", `${c.stats.done} · ${c.stats.failed}`],
    ["만든 숏폼", `${c.stats.shorts}개`],
    ["올린 용량", size(c.stats.uploaded_bytes)],
    ["살아 있는 세션", `${c.stats.live_sessions}개`],
  ];

  return (
    <AdminFrame current="/admin/users">
      <h1 className={H1}>{c.nickname ?? "닉네임 미설정"}</h1>
      <section className="flex flex-col gap-3">
        <h2 className={H2}>이메일</h2>
        <EmailReveal userId={c.id} masked={c.email_masked} />
      </section>
      <dl className="m-0 grid grid-cols-1 gap-px overflow-hidden rounded-sm border border-line bg-line md:grid-cols-3">
        {facts.map(([k, v]) => (
          <div key={k} className="flex flex-col gap-1 bg-surface px-4 py-3">
            <dt className="text-xs font-semibold text-fg-subtle">{k}</dt>
            <dd className="m-0 font-mono text-sm tabular-nums">{v}</dd>
          </div>
        ))}
      </dl>
      <section className="flex flex-col gap-3">
        <h2 className={H2}>프로젝트</h2>
        {projects.length === 0 ? (
          <p className={P}>프로젝트가 없어요.</p>
        ) : (
          <div className={TABLE_BOX}>
            <table className={TABLE}>
              <caption className="sr-only">프로젝트 목록(최근 것부터)</caption>
              <thead>
                <tr>
                  <th scope="col" className={TH}>번호</th>
                  <th scope="col" className={TH}>종류</th>
                  <th scope="col" className={TH}>상태</th>
                  <th scope="col" className={TH}>실패 단계</th>
                  <th scope="col" className={TH}>만든 시각</th>
                </tr>
              </thead>
              <tbody>
                {projects.map((p) => (
                  <tr key={p.id}>
                    <td className={`${TD} font-mono`} title={p.id}>{shortId(p.id)}</td>
                    <td className={TD}>{KIND[p.kind] ?? p.kind}</td>
                    <td className={TD}>
                      <span className="inline-flex items-center gap-2">
                        <span aria-hidden="true" className={`size-2 rounded-full ${p.status === "failed" ? "bg-danger" : p.status === "done" ? "bg-accent" : "bg-off"}`} />
                        {p.status}
                      </span>
                    </td>
                    <td className={TD}>{p.failed_stage ?? "-"}</td>
                    <td className={`${TD} font-mono tabular-nums`}>{kst(p.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </AdminFrame>
  );
}

/** 가린 이메일과 [원문 보기]. 원문은 POST로만 받고(캐시 안 됨) 부를 때마다 서버 감사 기록에 남는다. */
function EmailReveal({ userId, masked }: { userId: string; masked: string | null }) {
  const [reason, setReason] = useState("");
  const [email, setEmail] = useState<string | null | undefined>(undefined);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  if (!masked) return <p className={P}>이메일이 없는 계정이에요.</p>;

  async function reveal(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setFailed(false);
    const body: RevealEmailRequest = reason.trim() ? { reason: reason.trim() } : {};
    try {
      const res = await api<RevealedEmail>(`/api/v1/admin/users/${encodeURIComponent(userId)}/email`, {
        method: "POST",
        body: JSON.stringify(body),
      });
      setEmail(res.email);
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }

  if (email !== undefined) return <p className="m-0 font-mono text-base">{email ?? "없음"}</p>;
  return (
    <form onSubmit={reveal} className="flex flex-col gap-3">
      <p className="m-0 font-mono text-base">{masked}</p>
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex min-w-[240px] flex-1 flex-col gap-1 text-sm text-fg-muted">
          사유(선택, 100자까지)
          <input
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            maxLength={100}
            className="h-11 rounded-md border border-line-strong bg-bg px-3 text-base text-fg"
          />
        </label>
        <button type="submit" disabled={busy} className={BUTTON}>
          {busy ? "여는 중" : "원문 보기"}
        </button>
      </div>
      <p className="m-0 text-xs text-fg-subtle">원문을 열면 누가 언제 왜 열었는지 감사 기록에 남아요.</p>
      {failed && <p role="alert" className="m-0 text-sm text-danger">열지 못했어요. 다시 시도해 주세요.</p>}
    </form>
  );
}
