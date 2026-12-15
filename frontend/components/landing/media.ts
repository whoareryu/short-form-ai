/**
 * 소개 화면에 쓰는 실제 결과물. 갤러리·첫 화면 카드를 바꿀 때는 이 파일만 고친다:
 * 파일을 public/landing/에 넣고 CLIPS에 한 줄, 원본이 새로 생기면 SourceId·CREDITS에 한 줄, 보일 순서는 GALLERY·HERO에 적는다.
 * 파일은 public/landing/<name>.{mp4,webm,jpg}(360x640, 무음, 4~9초)에 있다.
 * 숏폼 원본 규칙은 docs/design/third-party-assets.md 5-1절(CC BY·CC0, 모르는 행인이 크게 나오는 장면은 빼기), 홍보 영상은 FLUX로 만든 가상 상품 사진으로 만든 것만 쓴다.
 * 새 클립을 넣을 때는 프레임을 뽑아 행인·로고를 보고 CREDITS에 원본과 라이선스를 적는다. 원본별 확인 근거는 docs/review-verification/landing-showcase.md.
 */
export type SourceId = "flowers" | "surf" | "ski" | "xian";

export const CREDITS: Record<SourceId, { title: string; author: string; url: string; license: string }> = {
  flowers: {
    title: "4K - Macro with flowers",
    author: "Not in Potato Quality(Efrain Lopez)",
    url: "https://youtu.be/FXhnu4kzgI0",
    license: "CC BY",
  },
  surf: {
    title: "SURFING IN CHINA EP 01 | Shuangyue Bay, Huizhou",
    author: "Salty Cheeks",
    url: "https://commons.wikimedia.org/wiki/File:SURFING_IN_CHINA_EP_01_-_Shuangyue_Bay,_Huizhou.webm",
    license: "CC BY 3.0",
  },
  ski: {
    title: "Krvavec Ski Resort Review: Slovenia's Hidden Ski Gem Revealed!",
    author: "Ride With R",
    url: "https://commons.wikimedia.org/wiki/File:Krvavec_Ski_Resort_Review-_Slovenia%27s_Hidden_Ski_Gem_Revealed!.webm",
    license: "CC BY 4.0",
  },
  xian: {
    title: "Xi'an Street Food Tour | 20 Must-Try Dishes from the Muslim Quarter Under $5!",
    author: "Nomad Journal",
    url: "https://commons.wikimedia.org/wiki/File:Xi%27an_Street_Food_Tour_-_20_Must-Try_Dishes_from_the_Muslim_Quarter_Under_$5!.webm",
    license: "CC BY 3.0",
  },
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
  light: { name: "short-flowers-light", title: "햇빛에 비친 풀잎", kind: "short", length: "0:27", source: "flowers" },
  surfBelong: { name: "short-surf-belong", title: "평생 소속감을 찾아 헤맸다", kind: "short", length: "0:21", source: "surf" },
  surfMom: { name: "short-surf-mom", title: "엄마가 서핑을 싫어했던 이유", kind: "short", length: "0:31", source: "surf" },
  skiRun: { name: "short-ski-run", title: "제일 좋아하는 건 정상에서 끝까지", kind: "short", length: "0:19", source: "ski" },
  skiMountain: { name: "short-ski-mountain", title: "슬로베니아 기준으로 큰 산이라고?", kind: "short", length: "0:39", source: "ski" },
  xianBurger: { name: "short-xian-burger", title: "입에서 녹는 중국식 버거?", kind: "short", length: "0:30", source: "xian" },
  xianDumpling: { name: "short-xian-dumpling", title: "만두 속에 국물이 들어있다고?", kind: "short", length: "0:35", source: "xian" },
  latte: { name: "promo-latte-hook", title: "군밤 크림 라떼 홍보 영상", kind: "promo", length: "0:24" },
  latteScenes: { name: "promo-latte-scenes", title: "사진 넉 장으로 짠 장면", kind: "promo", length: "0:24" },
} satisfies Record<string, Clip>;

export const BADGES: Record<Clip["kind"], string[]> = {
  short: ["숏폼"],
  promo: ["홍보 영상", "AI 음성"],
};

/** 갤러리 순서(소개 화면 "CutPick이 실제로 만든 영상"). 끝에 "영상 올리기" 칸이 붙는다. */
export const GALLERY: Clip[] = [
  CLIPS.surfBelong,
  CLIPS.xianBurger,
  CLIPS.latte,
  CLIPS.skiRun,
  CLIPS.surfMom,
  CLIPS.xianDumpling,
  CLIPS.latteScenes,
  CLIPS.skiMountain,
];

/** 첫 화면 부채꼴 다섯 장(왼쪽부터, 가운데 셋째가 맨 앞). */
export const HERO: Clip[] = [CLIPS.skiRun, CLIPS.xianBurger, CLIPS.surfBelong, CLIPS.latte, CLIPS.xianDumpling];
