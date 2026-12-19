/**
 * 사진·클립 올리기 검사. 백엔드 검증(사진 홍보 1~5장, 여행일지 3~20장, jpeg·png·webp, 장당 15MB)과 같은 값이다.
 * 여행일지 영상·브이로그(diaryIssues)는 사진·클립(mp4·mov) 3~20개, 클립 1개 이상, 클립 2GiB, 합계 4GiB(백엔드)와
 * 클립 3분, 합계 10분(작업자가 clips_too_long으로 거절하므로 미리 막는다)이다.
 */
const MAX_BYTES = 15 * 1024 * 1024;
const TYPES: Record<string, string> = { jpg: "image/jpeg", jpeg: "image/jpeg", png: "image/png", webp: "image/webp" };
export const PHOTO_ACCEPT = "image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp";

/** 올릴 수 있는 장수. */
export type PhotoLimits = { min: number; max: number };
export const PROMO_LIMITS: PhotoLimits = { min: 1, max: 5 };
export const TRAVEL_LIMITS: PhotoLimits = { min: 3, max: 20 };

/** 올릴 수 있는 사진이면 content type, 아니면 null. type이 비어 있으면 확장자로 보충한다. */
export function photoTypeOf(file: File): string | null {
  if (Object.values(TYPES).includes(file.type)) return file.type;
  if (file.type) return null;
  return TYPES[file.name.split(".").pop()?.toLowerCase() ?? ""] ?? null;
}

/** 만들기 전에 고칠 것. 빈 목록이면 올릴 수 있다. empty: 사진이 없을 때 문구. */
export function photoIssues(files: File[], { min, max }: PhotoLimits = PROMO_LIMITS, empty = "홍보할 상품·가게 사진을 1장 이상 올려 주세요"): string[] {
  if (files.length === 0) return [empty];
  const out: string[] = [];
  if (files.length < min) out.push(`사진은 ${min}장 이상 올려 주세요. ${min - files.length}장을 더 골라 주세요`);
  if (files.length > max) out.push(`사진은 ${max}장까지 올릴 수 있어요. ${files.length - max}장을 빼 주세요`);
  for (const f of files) {
    if (isHeic(f)) out.push(`${f.name}: ${HEIC_HELP}`);
    else if (!photoTypeOf(f)) out.push(`${f.name}: JPG · PNG · WEBP만 올릴 수 있어요`);
    else if (f.size > MAX_BYTES) out.push(`${f.name}: 한 장에 15MB 이하만 올릴 수 있어요`);
  }
  return out;
}

/** HEIC·HEIF(아이폰 기본 형식)는 받지 않는다. */
export const HEIC_HELP = "HEIC 사진은 올릴 수 없어요. JPG로 바꾸거나, 아이폰 설정 > 카메라 > 포맷 > 높은 호환성으로 찍어 주세요";
const isHeic = (f: File) => /^image\/hei[cf]/.test(f.type) || /\.hei[cf]$/i.test(f.name);

const GIB = 1024 ** 3;
const CLIP_TYPES: Record<string, string> = { mp4: "video/mp4", mov: "video/quicktime" };
export const DIARY_ACCEPT = `${PHOTO_ACCEPT},video/mp4,video/quicktime,.mp4,.mov`;
export const DIARY_LIMITS = {
  min: 3,
  max: 20,
  clipBytes: 2 * GIB,
  totalBytes: 4 * GIB,
  clipSeconds: 180,
  totalSeconds: 600,
};

/** 올릴 수 있는 클립이면 content type, 아니면 null. type이 비어 있으면 확장자로 보충한다. */
export function clipTypeOf(file: File): string | null {
  if (Object.values(CLIP_TYPES).includes(file.type)) return file.type;
  if (file.type) return null;
  return CLIP_TYPES[file.name.split(".").pop()?.toLowerCase() ?? ""] ?? null;
}

/** 클립(영상)인지. 형식을 모르는 영상 파일도 클립으로 보고 형식 안내를 띄운다. */
export const isClip = (file: File) => clipTypeOf(file) !== null || file.type.startsWith("video/");

/**
 * 사진·클립 하나. duration: 클립 길이(초). 읽는 중이면 undefined, 못 읽었으면 null(작업자가 다시 본다).
 * 길이 검사는 읽은 값만 본다. 읽는 중인 클립이 있으면 화면이 제출을 막고 기다린다.
 */
export type DiaryInput = { file: File; duration?: number | null };

/**
 * 여행일지(mode travel)·브이로그(mode vlog) 만들기 전에 고칠 것. 빈 목록이면 올릴 수 있다.
 * 여행일지는 사진만이어도 되고(사진 여행일지), 브이로그는 클립이 1개 이상 있어야 한다.
 */
export function diaryIssues(items: DiaryInput[], mode: "travel" | "vlog", empty: string): string[] {
  if (items.length === 0) return [empty];
  const { min, max, clipBytes, totalBytes, clipSeconds, totalSeconds } = DIARY_LIMITS;
  const out: string[] = [];
  if (items.length < min) out.push(`사진·영상은 ${min}개 이상 올려 주세요. ${min - items.length}개를 더 골라 주세요`);
  if (items.length > max) out.push(`사진·영상은 ${max}개까지 올릴 수 있어요. ${items.length - max}개를 빼 주세요`);
  const clips = items.filter((x) => isClip(x.file));
  if (mode === "vlog" && clips.length === 0) out.push("영상을 1개 이상 넣어 주세요. 사진만으로는 브이로그를 만들 수 없어요");
  for (const { file: f, duration } of items) {
    if (isClip(f)) {
      if (!clipTypeOf(f)) out.push(`${f.name}: 영상은 MP4 · MOV만 올릴 수 있어요`);
      else if (f.size > clipBytes) out.push(`${f.name}: 영상 하나는 2GB 이하만 올릴 수 있어요`);
      else if (duration && duration > clipSeconds) out.push(`${f.name}: 영상 하나는 3분 이하만 올릴 수 있어요. 잘라서 올려 주세요`);
    } else if (isHeic(f)) out.push(`${f.name}: ${HEIC_HELP}`);
    else if (!photoTypeOf(f)) out.push(`${f.name}: 사진은 JPG · PNG · WEBP만 올릴 수 있어요`);
    else if (f.size > MAX_BYTES) out.push(`${f.name}: 사진 한 장은 15MB 이하만 올릴 수 있어요`);
  }
  if (clips.length > 0) {
    if (items.reduce((sum, x) => sum + x.file.size, 0) > totalBytes) out.push("사진·영상을 모두 합쳐 4GB 이하로 올려 주세요");
    if (clips.reduce((sum, x) => sum + (x.duration ?? 0), 0) > totalSeconds) out.push("영상 길이를 모두 합쳐 10분 이하로 올려 주세요");
  }
  return out;
}
