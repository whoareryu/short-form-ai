import type { JobKind, Project, ProjectStatus } from "@/contracts/editing";

/** 헤더 단계: 0 업로드 · 1 인물 선택 · 2 자막 검토 · 3 결과. labels가 있으면(사진 프로젝트) 그 이름으로 보인다. */
export type StepperState = { step: number; skipped: boolean; failedAt: number; labels?: string[] };

/** 사진 프로젝트의 헤더 단계 이름. */
export const PHOTO_STEPS = ["올리기", "구성", "만들기", "완료"];

export type Screen = "upload_incomplete" | "processing" | "protagonist" | "transcript" | "result" | "failed";

/** 처리 단계 목록(01 전처리 … 04 렌더링)의 순서. 백엔드 작업 종류와 같다. */
export const STAGES: JobKind[] = ["preprocess", "analyze", "plan", "render"];
const PHOTO_STAGES: JobKind[] = ["compose", "promo_render"];
/** 여행일지 영상·브이로그(사진·클립 섞기). 사진 프로젝트와 같은 두 단계지만 작업 종류가 다르다. */
export const DIARY_STAGES: JobKind[] = ["diary_compose", "diary_render"];

/**
 * 원본 영상 하나 대신 입력(사진·클립) 여러 개로 만드는 프로젝트(사진 홍보, 여행일지, 여행일지 영상, 브이로그).
 * 영상 한 편을 받고, 진행은 구성 → 만들기 두 단계다.
 */
export const fromInputs = (p: Project) => p.kind !== "video";
/** 사진·클립을 섞어 만드는 프로젝트(diary_compose → diary_render). */
export const fromDiary = (p: Project) => p.kind === "travel_video" || p.kind === "vlog";

/** 프로젝트 종류에 맞는 처리 단계 목록. */
export function stagesOf(p: Project): JobKind[] {
  return fromDiary(p) ? DIARY_STAGES : fromInputs(p) ? PHOTO_STAGES : STAGES;
}

/** 다시 만들러 가는 화면. */
export function restartPathOf(p: Project): "/video" | "/photo" | "/travel" | "/vlog" {
  if (p.kind === "travel" || p.kind === "travel_video") return "/travel";
  if (p.kind === "vlog") return "/vlog";
  return p.kind === "photo" ? "/photo" : "/video";
}

/** 입력 프로젝트에서 사용자가 남긴 글의 이름(사진 홍보는 설명, 나머지는 메모)과 그 목적격("설명을", "메모를"). */
export const promptNameOf = (p: Project) => (p.kind === "photo" ? "설명" : "메모");
export const promptObjectOf = (p: Project) => (p.kind === "photo" ? "설명을" : "메모를");
/** 입력이 무엇인지("사진", 클립이 섞이면 "사진·영상"). */
export const inputNameOf = (p: Project) => (fromDiary(p) ? "사진·영상" : "사진");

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
    case "uploaded":
    case "preprocessing":
    case "analyzing":
    case "planning":
    case "rendering":
      return "processing";
    default: {
      // 새 상태가 생기면 여기서 타입 오류가 난다: 어느 화면인지 정해 위에 더한다.
      // 실행 중 모르는 값이 오면(배포 순서가 어긋날 때) 예전처럼 처리 중 화면으로 둔다.
      const unknown: never = status;
      void unknown;
      return "processing";
    }
  }
}

/** 처리 대기 화면에서 진행 중인 단계(stagesOf의 위치). 처리 상태가 아니면 -1. */
export function activeStage(p: Project): number {
  const at: Partial<Record<ProjectStatus, number>> =
    fromInputs(p)
      ? { uploaded: 0, planning: 0, rendering: 1 }
      : { uploaded: 0, preprocessing: 0, analyzing: 1, planning: 2, rendering: 3 };
  return at[p.status] ?? -1;
}

/** 실패했는데 실패 단계를 모르면 undefined: 틀린 단계에 실패를 찍지 않도록 단계 표시를 숨긴다. */
export function stepperOf(p: Project): StepperState | undefined {
  if (fromInputs(p)) return photoStepper(p);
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
    const failedAt = ({ preprocess: 1, analyze: analyzeStep, plan: 3, render: 3 } as Partial<Record<JobKind, number>>)[p.failed_stage];
    if (failedAt === undefined) return undefined;
    return { step: failedAt, skipped, failedAt };
  }
  return { step: step[p.status], skipped, failedAt: -1 };
}

/** 입력 프로젝트(홍보, 여행일지, 브이로그): 0 올리기 · 1 구성(compose) · 2 만들기(promo_render) · 3 완료. */
function photoStepper(p: Project): StepperState | undefined {
  const labels = PHOTO_STEPS;
  if (p.status === "failed") {
    const failedAt = p.failed_stage && ({ compose: 1, promo_render: 2, diary_compose: 1, diary_render: 2 } as Partial<Record<JobKind, number>>)[p.failed_stage];
    if (!failedAt) return undefined;
    return { step: failedAt, skipped: false, failedAt, labels };
  }
  const step = ({ uploaded: 1, planning: 1, rendering: 2, done: 3 } as Partial<Record<ProjectStatus, number>>)[p.status] ?? 0;
  return { step, skipped: false, failedAt: -1, labels };
}
