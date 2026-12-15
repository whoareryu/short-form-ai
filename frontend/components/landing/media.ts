/**
 * 소개 화면에 쓰는 실제 결과물. 갤러리·첫 화면 카드를 바꿀 때는 이 파일만 고친다:
 * 파일을 public/landing/에 넣고 CLIPS에 한 줄, 원본이 새로 생기면 SourceId·CREDITS에 한 줄, 보일 순서는 GALLERY·HERO에 적는다.
 * 파일은 public/landing/<name>.{mp4,webm,jpg}(360x640, 무음, 4~9초)에 있다.
 * 숏폼은 devlog/sources.py의 SOURCE_CREDITS에 있는 사람 없는 CC BY 원본으로 만든 것만, 홍보 영상은 FLUX로 만든 가상 상품 사진으로 만든 것만 쓴다.
 * 새 클립을 넣을 때는 프레임을 뽑아 사람·로고가 없는지 보고 CREDITS에 원본을 적는다.
 */
export type SourceId = "wicklow" | "flowers" | "camping";

export const CREDITS: Record<SourceId, { title: string; author: string; url: string }> = {
  wicklow: {
    title: "Free to use 4k drone footage | Wicklow Mountains, Ireland",
    author: "LuciannFilm",
    url: "https://youtu.be/PrltbUtix4g",
  },
  flowers: { title: "4K - Macro with flowers", author: "Not in Potato Quality(Efrain Lopez)", url: "https://youtu.be/FXhnu4kzgI0" },
  camping: { title: "Silent Camping & Sunrise Hike", author: "Andrei Lazăr", url: "https://youtu.be/W59wcBSNHRU" },
};

export type Clip = {
  name: string;
  title: string;
  kind: "short" | "promo";
  /** 카드 오른쪽 아래 길이 표시(이 미리보기가 아니라 결과물 전체 길이). */
  length: string;
  source?: SourceId;
};

export const CLIPS = {
  aerial: { name: "short-wicklow-aerial", title: "숲길 위를 지나는 드론 컷", kind: "short", length: "0:27", source: "wicklow" },
  lake: { name: "short-wicklow-lake", title: "비 갠 호숫가와 언덕", kind: "short", length: "0:27", source: "wicklow" },
  light: { name: "short-flowers-light", title: "햇빛에 비친 풀잎", kind: "short", length: "0:27", source: "flowers" },
  lantana: { name: "short-flowers-lantana", title: "바람에 흔들리는 꽃", kind: "short", length: "0:27", source: "flowers" },
  dusk: { name: "short-camping-dusk", title: "노을 진 능선과 모닥불", kind: "short", length: "0:30", source: "camping" },
  latte: { name: "promo-latte-hook", title: "군밤 크림 라떼 홍보 영상", kind: "promo", length: "0:24" },
  latteScenes: { name: "promo-latte-scenes", title: "사진 넉 장으로 짠 장면", kind: "promo", length: "0:24" },
} satisfies Record<string, Clip>;

export const BADGES: Record<Clip["kind"], string[]> = {
  short: ["숏폼"],
  promo: ["홍보 영상", "AI 음성"],
};

/** 갤러리 순서(소개 화면 "CutPick이 실제로 만든 영상"). 끝에 "영상 올리기" 칸이 붙는다. */
export const GALLERY: Clip[] = [CLIPS.aerial, CLIPS.latte, CLIPS.dusk, CLIPS.light, CLIPS.lake, CLIPS.latteScenes, CLIPS.lantana];

/** 첫 화면 부채꼴 다섯 장(왼쪽부터, 가운데 셋째가 맨 앞). */
export const HERO: Clip[] = [CLIPS.lake, CLIPS.dusk, CLIPS.latte, CLIPS.aerial, CLIPS.lantana];
