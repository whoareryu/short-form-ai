import type {
  AbortMultipartRequest,
  CompleteMultipartRequest,
  ConfirmTranscriptRequest,
  CreatedPhotoProject,
  CreatedProject,
  CreateDiaryProjectRequest,
  CreatePhotoProjectRequest,
  CreateTravelProjectRequest,
  CreateVideoProjectRequest,
  EditHookTitleRequest,
  EditSubtitleStyleRequest,
  InputUploadUrls,
  InputUploadUrlsRequest,
  MergePersonsRequest,
  MultipartUpload,
  Post,
  PartUrls,
  Project,
  ProjectList,
  SelectProtagonistRequest,
  SetTrainingConsentRequest,
  ShortFeedback,
  Shorts,
  SignPartsRequest,
  SplitPersonRequest,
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
export const createTravelProject = (req: CreateTravelProjectRequest) => api<CreatedPhotoProject>(`${P}/travel`, post(req));
export const createDiaryProject = (req: CreateDiaryProjectRequest) => api<CreatedPhotoProject>(`${P}/diary`, post(req));
/** 업로드 전 입력 일부의 업로드 URL을 다시 받는다(만료됐거나 실패한 입력만 다시 올릴 때). */
export const issueInputUploadUrls = (id: string, req: InputUploadUrlsRequest) =>
  api<InputUploadUrls>(`${P}/${id}/input-upload-urls`, post(req));
export const reissueUploadUrl = (id: string) => api<CreatedProject>(`${P}/${id}/upload-url`, post());
export const completeUpload = (id: string) => api<Project>(`${P}/${id}/upload-complete`, post());
export const startMultipartUpload = (id: string) => api<MultipartUpload>(`${P}/${id}/multipart-upload`, post());
export const signUploadParts = (id: string, req: SignPartsRequest) =>
  api<PartUrls>(`${P}/${id}/multipart-upload/parts`, post(req));
export const completeMultipartUpload = (id: string, req: CompleteMultipartRequest) =>
  api<Project>(`${P}/${id}/multipart-upload/complete`, post(req));
export const abortMultipartUpload = (id: string, req: AbortMultipartRequest) =>
  api<void>(`${P}/${id}/multipart-upload/abort`, post(req));
export const getProject = (id: string) => api<Project>(`${P}/${id}`);
export const listProjects = (limit = 20, offset = 0) => api<ProjectList>(`${P}?limit=${limit}&offset=${offset}`);
export const selectProtagonist = (id: string, req: SelectProtagonistRequest) =>
  api<Project>(`${P}/${id}/protagonist`, post(req));
export const mergePersons = (id: string, req: MergePersonsRequest) => api<Project>(`${P}/${id}/persons/merge`, post(req));
export const splitPerson = (id: string, req: SplitPersonRequest) => api<Project>(`${P}/${id}/persons/split`, post(req));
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
/** 숏폼 글을 통째로 바꾼다(영상은 다시 만들지 않는다). 응답은 저장한 글. */
export const editShortPost = (id: string, shortId: string, req: Post) =>
  api<Post>(`${shortPath(id, shortId)}/post`, { method: "PUT", body: JSON.stringify(req) });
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

/** 이 크기를 넘는 원본 영상은 나눠 올린다. 그 이하는 uploadToStorage 한 번. */
export const MULTIPART_THRESHOLD = 100 * 1024 * 1024;
const PART_CONCURRENCY = 4;
const PART_ATTEMPTS = 4; // 파트마다 처음 + 재시도 3번(1·2·4초 뒤)
const COMPLETE_ATTEMPTS = 3; // 합치기는 일시 오류면 2번 더(2·4초 뒤)

/**
 * 파트 하나를 올리고 ETag를 돌려준다. R2 CORS가 ETag 헤더를 노출해야 읽을 수 있다.
 * 조각(Blob)에는 type이 없어 Content-Type을 보내지 않는다(파트 URL은 길이만 서명에 묶는다).
 */
function putPart(url: string, part: Blob, onProgress: (loaded: number) => void, signal: AbortSignal): Promise<string> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) return reject(new DOMException("aborted", "AbortError"));
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", url);
    xhr.upload.onprogress = (e) => onProgress(e.loaded);
    xhr.onload = () => {
      const etag = xhr.getResponseHeader("ETag");
      if (xhr.status >= 200 && xhr.status < 300 && etag) resolve(etag);
      else reject(new Error(etag ? `part ${xhr.status}` : "part etag missing"));
    };
    xhr.onerror = () => reject(new Error("part network error"));
    xhr.onabort = () => reject(new DOMException("aborted", "AbortError"));
    signal.addEventListener("abort", () => xhr.abort(), { once: true });
    xhr.send(part);
  });
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/**
 * 큰 원본 영상을 파트로 나눠 동시에 4개씩 올리고, 합친 뒤 업로드 완료까지 부른다.
 * 실패한 파트는 새 URL(만료됐을 수 있다)로 다시 올린다. 끝내 실패하면 올린 파트를 버리고 오류를 던진다.
 */
export async function uploadMultipart(
  id: string,
  file: File,
  onProgress: (loaded: number, total: number) => void,
  signal: AbortSignal,
): Promise<Project> {
  const started = await startMultipartUpload(id);
  const { upload_id, part_size, parts } = started;
  /** 사용자가 취소했으면 올린 파트를 버리고 멈춘다. 시작을 기다리는 사이에 취소할 수 있어 리스너만으로는 모자란다. */
  const throwIfCancelled = () => {
    if (!signal.aborted) return;
    abortMultipartUpload(id, { upload_id }).catch(() => {}); // 못 버려도 버킷 수명 규칙이 하루 뒤 지운다
    throw new DOMException("aborted", "AbortError");
  };
  throwIfCancelled();
  const stop = new AbortController(); // 한 파트가 끝내 실패하면 나머지 파트도 멈춘다
  const onOuterAbort = () => stop.abort();
  signal.addEventListener("abort", onOuterAbort, { once: true });
  const loaded = parts.map(() => 0);
  const etags: string[] = [];
  const report = () => onProgress(loaded.reduce((a, b) => a + b, 0), file.size);

  async function send(i: number) {
    const part = parts[i];
    const from = (part.part_number - 1) * part_size;
    const blob = file.slice(from, from + part.size);
    let url = part.upload_url;
    for (let attempt = 1; ; attempt++) {
      try {
        etags[i] = await putPart(url, blob, (n) => ((loaded[i] = n), report()), stop.signal);
        loaded[i] = part.size;
        report();
        return;
      } catch (e) {
        loaded[i] = 0;
        report();
        if (stop.signal.aborted || attempt >= PART_ATTEMPTS) throw e;
        await sleep(1000 * 2 ** (attempt - 1));
        url = (await signUploadParts(id, { upload_id, part_numbers: [part.part_number] })).parts[0].upload_url;
      }
    }
  }

  let next = 0;
  async function lane() {
    while (next < parts.length && !stop.signal.aborted) await send(next++);
  }

  try {
    await Promise.all(Array.from({ length: Math.min(PART_CONCURRENCY, parts.length) }, lane));
    if (stop.signal.aborted) throw new DOMException("aborted", "AbortError");
  } catch (e) {
    stop.abort();
    abortMultipartUpload(id, { upload_id }).catch(() => {});
    throw e;
  } finally {
    signal.removeEventListener("abort", onOuterAbort);
  }
  throwIfCancelled();
  const req = { upload_id, parts: parts.map((p, i) => ({ part_number: p.part_number, etag: etags[i] })) };
  // 합치기가 오래 걸려 503(저장소)이나 502·504·524(터널 시간 초과)가 나면 다시 부른다.
  // 이미 합쳤으면 서버가 크기 확인으로 이어 가므로 안전하다
  for (let attempt = 1; ; attempt++) {
    try {
      return await completeMultipartUpload(id, req);
    } catch (e) {
      const transient = e instanceof ApiError && [502, 503, 504, 524].includes(e.status);
      if (!transient || attempt >= COMPLETE_ATTEMPTS || signal.aborted) throw e;
      await sleep(2000 * attempt);
    }
  }
}
