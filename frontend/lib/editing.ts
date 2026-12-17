import type {
  ConfirmTranscriptRequest,
  CreatedPhotoProject,
  CreatedProject,
  CreatePhotoProjectRequest,
  CreateVideoProjectRequest,
  EditHookTitleRequest,
  EditSubtitleStyleRequest,
  MergePersonsRequest,
  Project,
  SelectProtagonistRequest,
  SetTrainingConsentRequest,
  ShortFeedback,
  Shorts,
  SubmitShortFeedbackRequest,
  Transcript,
} from "@/contracts/editing";
import { api, ApiError } from "@/lib/api";

const P = "/api/v1/projects";
const post = (body?: unknown): RequestInit => ({ method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });

/** 프로젝트 만들기·업로드 완료 한도(429)를 화면 안내로 바꾼다. 한도 오류가 아니면 null. */
export function projectLimitMessage(e: unknown): string | null {
  if (!(e instanceof ApiError) || e.status !== 429) return null;
  if (e.error === "TooManyActiveProjects") return "진행 중인 프로젝트가 많아요. 하나가 끝난 뒤 다시 시도해 주세요.";
  if (e.error === "DailyProjectLimitReached") return "오늘 만들 수 있는 수를 다 썼어요. 내일 다시 시도해 주세요.";
  if (e.error === "ServiceBusy") return "지금 이용자가 많아요. 잠시 뒤 다시 시도해 주세요.";
  return null;
}

export const createProject = (req: CreateVideoProjectRequest) => api<CreatedProject>(P, post(req));
export const createPhotoProject = (req: CreatePhotoProjectRequest) => api<CreatedPhotoProject>(`${P}/photo`, post(req));
export const reissueUploadUrl = (id: string) => api<CreatedProject>(`${P}/${id}/upload-url`, post());
export const completeUpload = (id: string) => api<Project>(`${P}/${id}/upload-complete`, post());
export const getProject = (id: string) => api<Project>(`${P}/${id}`);
export const selectProtagonist = (id: string, req: SelectProtagonistRequest) =>
  api<Project>(`${P}/${id}/protagonist`, post(req));
export const mergePersons = (id: string, req: MergePersonsRequest) => api<Project>(`${P}/${id}/persons/merge`, post(req));
export const resetPersons = (id: string) => api<Project>(`${P}/${id}/persons/reset`, post());
export const getTranscript = (id: string) => api<Transcript>(`${P}/${id}/transcript`);
export const confirmTranscript = (id: string, req: ConfirmTranscriptRequest) =>
  api<Project>(`${P}/${id}/transcript/confirm`, post(req));
export const getShorts = (id: string) => api<Shorts>(`${P}/${id}/shorts`);
export const editHookTitle = (id: string, shortId: string, req: EditHookTitleRequest) =>
  api<Project>(`${P}/${id}/shorts/${encodeURIComponent(shortId)}/hook-title`, post(req));
export const editSubtitleStyle = (id: string, shortId: string, req: EditSubtitleStyleRequest) =>
  api<Project>(`${P}/${id}/shorts/${encodeURIComponent(shortId)}/style`, post(req));
const shortPath = (id: string, shortId: string) => `${P}/${id}/shorts/${encodeURIComponent(shortId)}`;
export const submitShortFeedback = (id: string, shortId: string, req: SubmitShortFeedbackRequest) =>
  api<ShortFeedback>(`${shortPath(id, shortId)}/feedback`, { method: "PUT", body: JSON.stringify(req) });
export const deleteShortFeedback = (id: string, shortId: string) =>
  api<void>(`${shortPath(id, shortId)}/feedback`, { method: "DELETE" });
/** 다운로드를 눌렀다고 알린다(204). 기록일 뿐이라 결과·실패는 무시한다. */
export function recordShortDownload(id: string, shortId: string): void {
  api<void>(`${shortPath(id, shortId)}/download`, post()).catch(() => {});
}
/** AI 개선 동의를 켜거나 끈다(언제든). */
export const setTrainingConsent = (id: string, req: SetTrainingConsentRequest) =>
  api<Project>(`${P}/${id}/training-consent`, { method: "PUT", body: JSON.stringify(req) });
export const retryProject = (id: string) => api<Project>(`${P}/${id}/retry`, post());

/**
 * presigned URL로 R2에 직접 올린다. fetch는 업로드 진행률을 주지 않아 XHR을 쓴다.
 * headers는 서명에 묶인 값(Content-Type)이라 그대로 보내야 한다.
 */
export function uploadToStorage(
  url: string,
  headers: Record<string, string>,
  file: File,
  onProgress: (loaded: number, total: number) => void,
  signal?: AbortSignal,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", url);
    for (const [k, v] of Object.entries(headers)) xhr.setRequestHeader(k, v);
    xhr.upload.onprogress = (e) => onProgress(e.loaded, e.lengthComputable ? e.total : file.size);
    xhr.onload = () => (xhr.status >= 200 && xhr.status < 300 ? resolve() : reject(new Error(`upload ${xhr.status}`)));
    xhr.onerror = () => reject(new Error("upload network error"));
    xhr.onabort = () => reject(new DOMException("aborted", "AbortError"));
    signal?.addEventListener("abort", () => xhr.abort());
    xhr.send(file);
  });
}
