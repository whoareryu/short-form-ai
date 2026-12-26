"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AppHeader } from "@/components/AppHeader";
import { FailedScreen } from "@/components/screens/FailedScreen";
import { Loading } from "@/components/screens/Loading";
import { NotFound } from "@/components/screens/NotFound";
import { ProcessingScreen } from "@/components/screens/ProcessingScreen";
import { ProtagonistScreen } from "@/components/screens/ProtagonistScreen";
import { ResultScreen } from "@/components/screens/ResultScreen";
import { TranscriptScreen } from "@/components/screens/TranscriptScreen";
import { UploadIncomplete } from "@/components/screens/UploadIncomplete";
import { WorkPage, WorkScene } from "@/components/WorkScene";
import type { Project } from "@/contracts/editing";
import { ApiError } from "@/lib/api";
import { getProject } from "@/lib/editing";
import { screenOf, stepperOf } from "@/lib/flow";
import { shortId } from "@/lib/format";

const POLL_MS = 5000;
const POLL_MAX_MS = 30000;

/** /projects/[id]: 프로젝트 status에 따라 화면을 고른다. 처리 중에는 5초마다 다시 읽어 자동으로 넘어간다. */
export function ProjectView({ id }: { id: string }) {
  const router = useRouter();
  const [project, setProject] = useState<Project | null>(null);
  const [error, setError] = useState<"not_found" | "network" | null>(null);

  /** 성공하면 true. 폴링이 오류 뒤 간격을 늘리는 데 쓴다. */
  const load = useCallback(async () => {
    try {
      setProject(await getProject(id));
      setError(null);
      return true;
    } catch (e) {
      // 로그인 세션이 없거나 끝났다: 로그인한 뒤 이 화면으로 돌아온다
      if (e instanceof ApiError && e.status === 401) {
        router.replace(`/login?next=${encodeURIComponent(`/projects/${id}`)}`);
        return false;
      }
      // 없는 id, UUID 형식이 아닌 id 모두 404 화면
      setError(e instanceof ApiError && (e.status === 404 || e.status === 422) ? "not_found" : "network");
      return false;
    }
  }, [id, router]);

  useEffect(() => {
    load();
  }, [load]);

  const screen = project ? screenOf(project.status) : null;
  // 응답을 받은 뒤에 다음 요청을 잡아 요청이 겹치지 않게 한다. 숨은 탭에서는 멈췄다가 다시 보이면 바로 읽는다. 오류가 나면 간격을 두 배로(최대 30초).
  useEffect(() => {
    if (screen !== "processing") return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let delay = POLL_MS;
    let busy = false;
    let stopped = false;
    const hidden = () => document.visibilityState === "hidden";
    const tick = async () => {
      timer = undefined;
      if (busy || stopped || hidden()) return;
      busy = true;
      const ok = await load();
      busy = false;
      delay = ok ? POLL_MS : Math.min(delay * 2, POLL_MAX_MS);
      if (!stopped && !hidden()) timer = setTimeout(tick, delay);
    };
    const onVisible = () => {
      if (hidden()) return;
      clearTimeout(timer);
      tick();
    };
    timer = setTimeout(tick, POLL_MS);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [screen, load]);

  if (error === "not_found") return <NotFound path={`/projects/${id}`} />;
  if (!project) {
    if (error === "network") return <LoadError onRetry={load} />;
    return <Loading />;
  }

  const props = { project, onChange: setProject };
  return (
    <WorkPage>
      {screen !== "upload_incomplete" && <AppHeader light stepper={stepperOf(project)} project={shortId(project.id)} />}
      {screen !== "upload_incomplete" && <BackToProjects />}
      {screen === "upload_incomplete" && <UploadIncomplete project={project} />}
      {screen === "processing" && <ProcessingScreen {...props} />}
      {screen === "protagonist" && <ProtagonistScreen {...props} />}
      {screen === "transcript" && <TranscriptScreen {...props} />}
      {screen === "result" && <ResultScreen {...props} />}
      {screen === "failed" && <FailedScreen {...props} />}
    </WorkPage>
  );
}

function LoadError({ onRetry }: { onRetry: () => void }) {
  return (
    <WorkPage>
      <AppHeader light />
      <WorkScene className="flex flex-col items-start gap-5 px-5 py-16 md:px-16 md:py-24">
        <div role="alert" className="flex flex-col gap-3">
          <h1 className="m-0 text-title-work text-ink">프로젝트를 불러오지 못했어요</h1>
          <p className="m-0 text-base leading-[1.6] text-fg-muted">네트워크 연결을 확인한 뒤 다시 시도해 주세요.</p>
        </div>
        <button type="button" onClick={onRetry} className="h-12 rounded-[10px] bg-accent px-[26px] text-[15px] font-bold text-accent-ink transition-transform active:scale-[0.98]">
          다시 시도
        </button>
      </WorkScene>
    </WorkPage>
  );
}

/** 헤더 아래 작은 줄: 내 작업 목록으로 돌아가는 링크. */
function BackToProjects() {
  return (
    <div className="scene bg-paper px-5 pt-3 md:px-10">
      <Link
        href="/projects"
        className="inline-flex min-h-11 items-center gap-1.5 text-sm font-semibold text-fg-muted no-underline [@media(hover:hover)]:hover:text-fg"
      >
        <svg aria-hidden="true" viewBox="0 0 16 16" className="size-3.5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
          <path d="M10 3.5 5.5 8 10 12.5" />
        </svg>
        내 작업으로
      </Link>
    </div>
  );
}
