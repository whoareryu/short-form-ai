import type { JobKind, Project, ProjectStatus } from "@/contracts/editing";

/** 헤더 단계: 0 업로드 · 1 인물 선택 · 2 자막 검토 · 3 결과. */
export type StepperState = { step: number; skipped: boolean; failedAt: number };

export type Screen = "upload_incomplete" | "processing" | "protagonist" | "transcript" | "result" | "failed";

/** 처리 단계 목록(01 전처리 … 04 렌더링)의 순서. 백엔드 작업 종류와 같다. */
export const STAGES: JobKind[] = ["preprocess", "analyze", "plan", "render"];

export function screenOf(status: ProjectStatus): Screen {
  switch (status) {
    case "awaiting_upload":
      return "upload_incomplete";
    case "awaiting_protagonist":
      return "protagonist";
    case "awaiting_transcript_review":
      return "transcript";
    case "done":
      return "result";
    case "failed":
      return "failed";
    default: // uploaded, preprocessing, analyzing, planning, rendering
      return "processing";
  }
}

/** 처리 대기 화면에서 진행 중인 단계(STAGES의 위치). 처리 상태가 아니면 -1. */
export function activeStage(status: ProjectStatus): number {
  return ({ uploaded: 0, preprocessing: 0, analyzing: 1, planning: 2, rendering: 3 } as Partial<Record<ProjectStatus, number>>)[status] ?? -1;
}

/** 실패했는데 실패 단계를 모르면 undefined: 틀린 단계에 실패를 찍지 않도록 단계 표시를 숨긴다. */
export function stepperOf(p: Project): StepperState | undefined {
  const skipped = p.media_kind === "silent";
  const analyzeStep = skipped ? 3 : 2; // 무음 영상은 자막 검토를 건너뛴다
  const step: Record<ProjectStatus, number> = {
    awaiting_upload: 0,
    uploaded: 1,
    preprocessing: 1,
    awaiting_protagonist: 1,
    analyzing: analyzeStep,
    awaiting_transcript_review: 2,
    planning: 3,
    rendering: 3,
    done: 3,
    failed: 0,
  };
  if (p.status === "failed") {
    if (p.failed_stage === null) return undefined;
    const failedAt = { preprocess: 1, analyze: analyzeStep, plan: 3, render: 3, compose: 3, promo_render: 3 }[p.failed_stage];
    return { step: failedAt, skipped, failedAt };
  }
  return { step: step[p.status], skipped, failedAt: -1 };
}
