"use client";

import { useState } from "react";
import type { ScreenProps } from "@/components/screens/types";
import { STAGE_INFO, StageList } from "@/components/StageList";
import { WorkScene } from "@/components/WorkScene";
import { ApiError } from "@/lib/api";
import { MAX_MINUTES } from "@/components/upload/check";
import { getProject, retryProject } from "@/lib/editing";
import { fromInputs, inputNameOf, promptObjectOf, restartPathOf, stagesOf } from "@/lib/flow";

const pad = (n: number) => String(n).padStart(2, "0");
/** ISO → "2026-12-03 14:22"(로컬 시간). */
function stamp(iso: string): string {
  const d = new Date(iso);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

const RETRY_LIMIT_FALLBACK = "다시 시도 횟수를 모두 썼어요. 영상을 다시 올려 주세요.";

/**
 * 6a/6b: failed. 실패한 단계(failed_stage)를 알면 그 단계부터 다시 시도할 수 있다.
 * 단계를 모르면(6b) 다시 시도를 막고, 단계 목록도 보여 줄 위치가 없어 숨긴다.
 * 다시 시도는 프로젝트마다 횟수 제한이 있다. 남은 횟수(retries_left)가 0이거나 429를 받으면 다시 시도를 더 권하지 않는다.
 */
export function FailedScreen({ project, onChange }: ScreenProps) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const photo = fromInputs(project);
  const inputs = inputNameOf(project);
  const fallback = photo ? `다시 시도 횟수를 모두 썼어요. ${inputs}을 다시 올려 주세요.` : RETRY_LIMIT_FALLBACK;
  // 원본(클립)이 너무 긴 실패는 다시 해도 같다. 횟수 안내 대신 새로 올리라고 한다
  const clipsTooLong = project.failure_code === "clips_too_long";
  const tooLong = project.failure_code === "source_too_long" || clipsTooLong;
  const [limitMessage, setLimitMessage] = useState<string | null>(project.retries_left === 0 && !tooLong ? fallback : null);
  const stage = project.failed_stage;
  const name = stage ? STAGE_INFO[stage].name : null;
  const retryable = stage !== null && limitMessage === null && !tooLong;
  const restart = { href: restartPathOf(project), label: photo ? "새로 만들기" : "새 영상 올리기" };

  const retry = async () => {
    if (busy) return;
    setBusy(true);
    setError(false);
    try {
      onChange(await retryProject(project.id));
    } catch (e) {
      // 409: 이미 다른 상태로 넘어갔다. 서버 상태를 다시 읽는다.
      if (e instanceof ApiError && e.status === 409) {
        try {
          onChange(await getProject(project.id));
          return;
        } catch {}
      }
      // 429: 재시도 횟수를 모두 썼다. 영상을 다시 올려야 한다.
      if (e instanceof ApiError && e.status === 429) {
        setLimitMessage(typeof e.detail === "string" ? e.detail : fallback);
        return;
      }
      setError(true);
    } finally {
      setBusy(false);
    }
  };

  const code = [project.failure_code?.toUpperCase(), stamp(project.updated_at)].filter(Boolean).join(" · ");
  const outline = "flex h-12 items-center rounded-[10px] border border-line-strong bg-surface px-6 text-base font-semibold text-fg no-underline transition-transform active:scale-[0.98] [@media(hover:hover)]:hover:bg-raised";

  return (
    <WorkScene
      className="grid grid-cols-1 items-start gap-12 px-5 pb-14 pt-10 md:px-16 md:pb-[88px] md:pt-20 lg:grid-cols-[minmax(0,6fr)_minmax(0,5fr)] lg:gap-[72px]"
    >
      <div className="flex flex-col gap-7">
        <span className="flex items-center gap-2 text-[13px] font-semibold text-danger">
          <span aria-hidden="true" className="size-1.5 rounded-full bg-danger" />
          처리 실패{name && ` · ${name}`}
        </span>
        <h1 className="m-0 text-title-work text-ink">
          {name ?? "처리"} 중에
          <br />
          멈췄어요
        </h1>
        <div className="panel flex flex-col gap-2 rounded-2xl p-5">
          <span className="text-[13px] font-semibold text-fg-subtle">사유</span>
          <span className="text-base leading-[1.6]">{reasonText(project.failure_code, name)}</span>
          <span className="font-mono text-xs text-fg-subtle">{code}</span>
        </div>

        {error && (
          <div role="alert" className="flex flex-col gap-1 scene rounded-xl border border-danger bg-surface px-4 py-3.5 text-sm leading-[1.55]">
            <strong className="font-bold text-danger">다시 시도하지 못했어요</strong>
            <span className="text-fg-muted">네트워크 연결을 확인한 뒤 다시 눌러 주세요.</span>
          </div>
        )}

        {limitMessage && (
          <div role="alert" className="flex flex-col gap-1 scene rounded-xl border border-danger bg-surface px-4 py-3.5 text-sm leading-[1.55]">
            <strong className="font-bold text-danger">더 이상 다시 시도할 수 없어요</strong>
            <span className="text-fg-muted">{limitMessage}</span>
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2.5">
          {limitMessage ? (
            <a href={restart.href} className="flex h-12 items-center rounded-[10px] bg-accent px-[26px] text-base font-bold text-accent-ink no-underline transition-transform active:scale-[0.98]">
              {restart.label}
            </a>
          ) : retryable ? (
            <>
              <button
                type="button"
                aria-disabled={busy}
                onClick={retry}
                className="flex h-12 items-center rounded-[10px] bg-accent px-7 text-base font-bold text-accent-ink transition-transform active:scale-[0.98]"
              >
                다시 시도
              </button>
              <a href={restart.href} className={outline}>
                {restart.label}
              </a>
            </>
          ) : (
            <a href={restart.href} className="flex h-12 items-center rounded-[10px] bg-accent px-[26px] text-base font-bold text-accent-ink no-underline transition-transform active:scale-[0.98]">
              {restart.label}
            </a>
          )}
        </div>
        {!limitMessage && (
          <span className="text-sm leading-[1.6] text-fg-muted">
            {retryable
              ? `다시 시도하면 ${name}부터 이어서 진행해요. ${photo ? `올린 ${inputs}과 ${project.kind === "photo" ? "설명은" : "메모는"}` : "고른 주인공과 고친 자막은"} 그대로 남아 있어요.`
              : clipsTooLong
                ? "클립 하나는 3분, 모두 합쳐 10분 이하로 줄여 처음부터 다시 올려 주세요."
                : tooLong
                ? `${MAX_MINUTES}분 이하로 줄인 영상을 처음부터 다시 올려 주세요.`
                : photo
                ? `지금은 이어서 다시 시도할 수 없어요. ${inputs}과 ${promptObjectOf(project)} 처음부터 다시 올려 주세요.`
                : "지금은 이어서 다시 시도할 수 없어요. 영상을 MP4(AAC 음성)로 내보내 처음부터 올려 주세요."}
          </span>
        )}
      </div>

      {stage && (
        <div className="panel rounded-2xl px-5 py-1 md:px-6 [&>ol]:border-t-0">
          <StageList stages={stagesOf(project)} failed={stagesOf(project).indexOf(stage)} />
        </div>
      )}
    </WorkScene>
  );
}

/**
 * 사유 문구. 백엔드 failure_reason은 단계 이름이 영문(예: "render 단계 …")이라 화면에서는 코드와 단계로 다시 만든다.
 * 실패 사유별 상세 문구와 오류 코드 체계는 아직 미정이다.
 */
function reasonText(code: string | null, stage: string | null): string {
  const where = stage ? `${stage} 단계에서` : "처리 중에";
  if (code === "lease_expired") return `${where} 처리 시간이 너무 오래 걸려 멈췄어요.`;
  if (code === "job_failed") return `${where} 문제가 생겨 처리하지 못했어요.`;
  if (code === "worker_unavailable") return "지금 처리 서버가 응답하지 않아요. 잠시 뒤 다시 시도해 주세요.";
  if (code === "source_too_long") return `영상이 너무 길어요. ${MAX_MINUTES}분 이하 영상을 올려 주세요.`;
  if (code === "clips_too_long") return "영상이 너무 길어요. 클립은 3분, 합계 10분 이하로 올려 주세요.";
  return "처리 중 알 수 없는 문제가 생겼어요.";
}
