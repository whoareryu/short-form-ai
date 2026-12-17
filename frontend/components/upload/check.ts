import { clock2 } from "@/lib/format";

export type VideoMeta = { duration: number; width: number; height: number };
export type Issue = { label: string; reason: string };

const MAX_SEC = 1800;
/** 올릴 수 있는 영상 길이(분). 실패 안내도 이 값을 쓴다(작업자 상한 60분보다 작다). */
export const MAX_MINUTES = MAX_SEC / 60;
const MAX_SIDE = 1080;
const TYPES: Record<string, string> = { mp4: "video/mp4", mov: "video/quicktime", webm: "video/webm" };
export const ACCEPT = "video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm";

/** 올릴 수 있는 형식이면 content type, 아니면 null. 일부 OS는 .mov의 type을 비워 두므로 확장자로 보충한다. */
export function contentTypeOf(file: File): string | null {
  if (Object.values(TYPES).includes(file.type)) return file.type;
  if (file.type) return null;
  return TYPES[file.name.split(".").pop()?.toLowerCase() ?? ""] ?? null;
}

/** <video> 메타데이터로 길이와 해상도를 읽는다. */
export function readMeta(url: string): Promise<VideoMeta> {
  return new Promise((resolve, reject) => {
    const v = document.createElement("video");
    v.preload = "metadata";
    v.muted = true;
    v.onloadedmetadata = () => resolve({ duration: v.duration, width: v.videoWidth, height: v.videoHeight });
    v.onerror = () => reject(new Error("metadata"));
    v.src = url;
  });
}

/** 길이 30분 이하, 해상도 1080p 이하(세로 영상은 짧은 변 기준). */
export function issuesOf(m: VideoMeta): Issue[] {
  const out: Issue[] = [];
  if (!(m.duration <= MAX_SEC)) out.push({ label: `길이 ${clock2(m.duration)}`, reason: `${MAX_MINUTES}분 이하만 올릴 수 있어요` });
  if (Math.min(m.width, m.height) > MAX_SIDE)
    out.push({ label: `해상도 ${m.width}×${m.height}`, reason: "1080p 이하만 올릴 수 있어요" });
  return out;
}

/** 실패 항목에 맞춘 해결 안내. */
export function hintOf(issues: Issue[]): string {
  const len = issues.some((i) => i.label.startsWith("길이"));
  const res = issues.some((i) => i.label.startsWith("해상도"));
  if (len && res) return `편집 앱에서 ${MAX_MINUTES}분 이하로 자르고 1080p로 내보낸 뒤 다시 올려 주세요.`;
  if (len) return `편집 앱에서 ${MAX_MINUTES}분 이하로 자른 뒤 다시 올려 주세요.`;
  if (res) return "편집 앱에서 1080p로 내보낸 뒤 다시 올려 주세요.";
  return "MP4 · MOV · WEBM 영상으로 내보낸 뒤 다시 올려 주세요.";
}
