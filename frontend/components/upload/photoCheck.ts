/** 사진 올리기 검사. 백엔드 검증(사진 홍보 1~5장, 여행일지 3~20장, jpeg·png·webp, 장당 15MB)과 같은 값이다. */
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
    if (!photoTypeOf(f)) out.push(`${f.name}: JPG · PNG · WEBP만 올릴 수 있어요(HEIC는 JPG로 바꿔 주세요)`);
    else if (f.size > MAX_BYTES) out.push(`${f.name}: 한 장에 15MB 이하만 올릴 수 있어요`);
  }
  return out;
}
