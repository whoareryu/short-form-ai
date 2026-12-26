"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AppHeader } from "@/components/AppHeader";
import { WorkPage, WorkScene } from "@/components/WorkScene";
import { SiteFooter } from "@/components/landing/SiteFooter";
import { WRAP } from "@/components/landing/ui";
import type { ProjectKind, ProjectStatus, ProjectSummary } from "@/contracts/editing";
import { useMe } from "@/lib/auth";
import { listProjects } from "@/lib/editing";

const PAGE = 20;
const POLL_MS = 15000;

type Tone = "work" | "wait" | "done" | "fail" | "idle";
/** 백엔드 상태 → 목록에 보일 말. work: 작업자가 처리 중(다시 불러오기 대상), wait: 사용자 차례. */
const STATUS: Record<ProjectStatus, { label: string; tone: Tone }> = {
  awaiting_upload: { label: "올리기 안 끝남", tone: "idle" },
  uploaded: { label: "처리 중 · 대기", tone: "work" },
  preprocessing: { label: "처리 중 · 준비", tone: "work" },
  analyzing: { label: "처리 중 · 분석", tone: "work" },
  planning: { label: "처리 중 · 구성", tone: "work" },
  rendering: { label: "처리 중 · 만들기", tone: "work" },
  awaiting_protagonist: { label: "인물을 골라 주세요", tone: "wait" },
  awaiting_transcript_review: { label: "자막을 확인해 주세요", tone: "wait" },
  done: { label: "완료", tone: "done" },
  failed: { label: "실패", tone: "fail" },
};

const BADGE: Record<Tone, string> = {
  work: "border-accent-text/40 text-accent-text",
  wait: "border-accent bg-accent text-accent-ink",
  done: "border-line-strong text-fg",
  fail: "border-danger/50 text-danger",
  idle: "border-line text-fg-muted",
};

const TIME = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul",
  year: "numeric",
  month: "long",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit",
});

const BTN = "inline-flex h-12 items-center rounded-[10px] px-[26px] text-[15px] font-bold no-underline transition-transform active:scale-[0.98]";

/**
 * /projects: 내가 만든 작업 목록(최근 순). 처리 중인 항목이 있으면 15초마다 다시 읽고, 탭이 숨겨지면 멈춘다.
 * 목록 응답(GET /api/v1/projects 요약 항목)에는 종류·결과 수가 없어 원본 이름·만든 시각·상태만 보인다.
 */
export function ProjectsScreen() {
  const router = useRouter();
  const me = useMe();
  const [items, setItems] = useState<ProjectSummary[] | null>(null);
  const [next, setNext] = useState<number | null>(null);
  const [error, setError] = useState(false);
  const [more, setMore] = useState(false);
  const [reads, setReads] = useState(0); // 읽기가 끝날 때마다(성공·실패) 늘어 다음 읽기를 잡는다

  useEffect(() => {
    if (me === null) router.replace("/login?next=/projects");
  }, [me, router]);

  /** 지금까지 펼친 쪽 수만큼 처음부터 다시 읽는다. */
  const load = useCallback(async (pages: number) => {
    try {
      const all: ProjectSummary[] = [];
      let offset: number | null = 0;
      for (let i = 0; i < pages && offset !== null; i++) {
        const r = await listProjects(PAGE, offset);
        all.push(...r.projects);
        offset = r.next_offset;
      }
      setItems(all);
      setNext(offset);
      setError(false);
    } catch {
      setError(true);
    } finally {
      setReads((n) => n + 1);
    }
  }, []);

  useEffect(() => {
    if (me) load(1);
  }, [me, load]);

  const pages = items ? Math.max(1, Math.ceil(items.length / PAGE)) : 1;
  const working = items?.some((p) => STATUS[p.status].tone === "work") ?? false;
  // 처리 중 항목이 있으면 읽기가 끝날 때마다 다음 읽기를 15초 뒤로 잡는다. 숨은 탭에서는 잡지 않고, 다시 보이면 바로 읽는다.
  useEffect(() => {
    if (!working) return;
    const hidden = () => document.visibilityState === "hidden";
    let timer = hidden() ? undefined : setTimeout(() => load(pages), POLL_MS);
    const onVisible = () => {
      clearTimeout(timer);
      timer = undefined;
      if (!hidden()) load(pages);
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [working, pages, reads, load]);

  const loadMore = async () => {
    setMore(true);
    await load(pages + 1);
    setMore(false);
  };

  return (
    <WorkPage>
      <AppHeader light contained />
      <WorkScene>
        <div className={`${WRAP} flex flex-col gap-8 pb-20 pt-12 md:gap-10 md:pb-28 md:pt-16`}>
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div className="flex flex-col gap-2">
              <h1 className="m-0 font-display text-display-section text-ink">내 작업</h1>
              <p className="m-0 text-base leading-[1.6] text-fg-muted">처리는 5~15분쯤 걸려요. 창을 닫아도 계속되니 여기서 다시 열어 보세요.</p>
            </div>
            {items && items.length > 0 && (
              <Link href="/video" className={`${BTN} bg-accent text-accent-ink`}>
                새로 만들기
              </Link>
            )}
          </div>

          {error && !items && (
            <div role="alert" className="panel flex flex-col items-start gap-4 rounded-2xl p-6 md:p-8">
              <p className="m-0 text-base font-semibold text-fg">목록을 불러오지 못했어요</p>
              <p className="m-0 text-[15px] leading-[1.6] text-fg-muted">네트워크 연결을 확인한 뒤 다시 시도해 주세요.</p>
              <button type="button" onClick={() => load(1)} className={`${BTN} bg-accent text-accent-ink`}>
                다시 시도
              </button>
            </div>
          )}

          {!items && !error && (
            <ul aria-busy="true" aria-label="작업 목록을 불러오는 중" className="m-0 flex list-none flex-col gap-3 p-0">
              {[0, 1, 2].map((i) => (
                <li key={i} className="panel h-[84px] rounded-2xl" />
              ))}
            </ul>
          )}

          {items && items.length === 0 && (
            <div className="panel flex flex-col items-start gap-4 rounded-2xl p-8 md:p-12">
              <p className="m-0 text-title-sub text-ink">아직 만든 게 없어요</p>
              <p className="m-0 text-[15px] leading-[1.6] text-fg-muted">긴 영상을 올리면 숏폼으로 쓸 장면을 골라 편집해 드려요.</p>
              <Link href="/video" className={`${BTN} mt-2 bg-accent text-accent-ink`}>
                숏폼 만들기
              </Link>
            </div>
          )}

          {items && items.length > 0 && (
            <div className="flex flex-col gap-4">
              {error && (
                <p role="status" className="m-0 text-sm text-danger">
                  최신 상태를 불러오지 못했어요. 잠시 뒤 다시 읽을게요.
                </p>
              )}
              <ul className="m-0 flex list-none flex-col gap-3 p-0">
                {items.map((p) => (
                  <li key={p.id}>
                    <ProjectRow project={p} />
                  </li>
                ))}
              </ul>
              {next !== null && (
                <button
                  type="button"
                  onClick={loadMore}
                  disabled={more}
                  className={`${BTN} self-center border border-line-strong bg-surface text-fg disabled:opacity-60 [@media(hover:hover)]:hover:bg-raised`}
                >
                  {more ? "불러오는 중…" : "더 보기"}
                </button>
              )}
            </div>
          )}
        </div>
      </WorkScene>
      <SiteFooter />
    </WorkPage>
  );
}

/** 종류 이름은 헤더 카테고리 이름과 같게 쓴다. 여행일지는 사진만이든 클립이 섞였든 하나로 보인다. */
const KIND: Record<ProjectKind, string> = {
  video: "숏폼·릴스",
  photo: "마케팅 영상",
  vlog: "브이로그",
  travel: "여행일지",
  travel_video: "여행일지",
};

function ProjectRow({ project: p }: { project: ProjectSummary }) {
  const s = STATUS[p.status];
  return (
    <Link
      href={`/projects/${p.id}`}
      className="panel group flex min-h-[84px] items-center gap-3 rounded-2xl px-5 py-4 no-underline transition-[background-color,border-color] duration-150 md:gap-6 md:px-6 [@media(hover:hover)]:hover:border-line-strong [@media(hover:hover)]:hover:bg-raised"
    >
      <div className="flex min-w-0 flex-1 flex-col gap-1.5">
        <span className="truncate text-[16px] font-semibold text-fg">{p.filename}</span>
        <span className="text-[13px] text-fg-subtle">
          {KIND[p.kind]}
          {p.shorts_count > 0 && <> · 결과 {p.shorts_count}편</>}
          {" · "}
          <time dateTime={p.created_at} className="tabular-nums">
            {TIME.format(new Date(p.created_at))}
          </time>
        </span>
      </div>
      <span className={`inline-flex flex-none items-center gap-1.5 whitespace-nowrap rounded-full border px-3 py-1.5 text-[13px] font-semibold ${BADGE[s.tone]}`}>
        {s.tone === "work" && <span aria-hidden="true" className="size-1.5 rounded-full bg-accent-text motion-safe:animate-pulse" />}
        {s.label}
      </span>
      <svg aria-hidden="true" viewBox="0 0 16 16" className="hidden size-4 flex-none text-fg-subtle transition-transform duration-150 sm:block [@media(hover:hover)]:group-hover:translate-x-0.5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
        <path d="M6 3.5 10.5 8 6 12.5" />
      </svg>
    </Link>
  );
}
