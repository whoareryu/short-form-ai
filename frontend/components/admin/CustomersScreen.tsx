"use client";

import { useState } from "react";
import Link from "next/link";
import {
  AdminFrame,
  AdminStatus,
  BUTTON,
  H1,
  NUM,
  P,
  size,
  TABLE,
  TABLE_BOX,
  TD,
  TH,
  kst,
  useAdminApi,
} from "@/components/admin/AdminFrame";
import type { Customer, CustomerPage } from "@/contracts/admin";
import { api } from "@/lib/api";

const PROVIDER: Record<string, string> = { google: "구글", kakao: "카카오" };

/** /admin/users: 가입자 목록. 최근 활동 순 50명씩, [더 보기]로 이어 읽는다. 이름·파일 이름은 서버가 보내지 않는다. */
export function CustomersScreen() {
  const first = useAdminApi<CustomerPage>("/api/v1/admin/users");
  const [more, setMore] = useState<{ items: Customer[]; cursor: string | null } | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  if (first.kind !== "ok")
    return (
      <AdminFrame current="/admin/users">
        <AdminStatus load={first} />
      </AdminFrame>
    );

  const items = [...first.data.items, ...(more?.items ?? [])];
  const cursor = more ? more.cursor : first.data.next_cursor;

  async function loadMore() {
    if (!cursor) return;
    setBusy(true);
    setFailed(false);
    try {
      const page = await api<CustomerPage>(`/api/v1/admin/users?cursor=${encodeURIComponent(cursor)}`);
      setMore((m) => ({ items: [...(m?.items ?? []), ...page.items], cursor: page.next_cursor }));
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }

  return (
    <AdminFrame current="/admin/users">
      <div className="flex flex-col gap-2">
        <h1 className={H1}>고객</h1>
        <p className={P}>최근 활동 순이에요. 이메일 원문은 사용자 화면에서 열 수 있고, 열 때마다 감사 기록에 남아요.</p>
      </div>
      {items.length === 0 ? (
        <p className={P}>아직 가입한 사람이 없어요.</p>
      ) : (
        <div className={TABLE_BOX}>
          <table className={TABLE}>
            <caption className="sr-only">가입자 목록</caption>
            <thead>
              <tr>
                <th scope="col" className={TH}>닉네임</th>
                <th scope="col" className={TH}>이메일</th>
                <th scope="col" className={TH}>제공자</th>
                <th scope="col" className={TH}>가입</th>
                <th scope="col" className={TH}>최근 활동</th>
                <th scope="col" className={`${TH} text-right`}>프로젝트(영상·사진)</th>
                <th scope="col" className={`${TH} text-right`}>완료·실패</th>
                <th scope="col" className={`${TH} text-right`}>숏폼</th>
                <th scope="col" className={`${TH} text-right`}>올린 용량</th>
                <th scope="col" className={`${TH} text-right`}>세션</th>
              </tr>
            </thead>
            <tbody>
              {items.map((c) => (
                <tr key={c.id} className="hover:bg-raised">
                  <td className={TD}>
                    <Link href={`/admin/users/${c.id}`} className="font-semibold text-accent-text">
                      {c.nickname ?? "미설정"}
                    </Link>
                  </td>
                  <td className={`${TD} text-fg-muted`}>{c.email_masked ?? "없음"}</td>
                  <td className={TD}>{PROVIDER[c.provider] ?? c.provider}</td>
                  <td className={`${TD} font-mono tabular-nums`}>{kst(c.created_at).slice(0, 10)}</td>
                  <td className={`${TD} font-mono tabular-nums`}>{kst(c.last_active_at)}</td>
                  <td className={`${TD} ${NUM}`}>
                    {c.stats.projects} ({c.stats.video_projects}·{c.stats.photo_projects})
                  </td>
                  <td className={`${TD} ${NUM}`}>
                    {c.stats.done}·{c.stats.failed}
                  </td>
                  <td className={`${TD} ${NUM}`}>{c.stats.shorts}</td>
                  <td className={`${TD} ${NUM}`}>{size(c.stats.uploaded_bytes)}</td>
                  <td className={`${TD} ${NUM}`}>{c.stats.live_sessions}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {cursor && (
        <div className="flex items-center gap-3">
          <button type="button" onClick={loadMore} disabled={busy} className={BUTTON}>
            {busy ? "불러오는 중" : "더 보기"}
          </button>
          {failed && <p role="alert" className="m-0 text-sm text-danger">불러오지 못했어요. 다시 눌러 주세요.</p>}
        </div>
      )}
    </AdminFrame>
  );
}
