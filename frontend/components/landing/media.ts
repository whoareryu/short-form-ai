/**
 * 첫 화면과 카테고리 화면에 쓰는 실제 결과물 클립 목록. 카테고리마다 보일 클립은 categories.ts에서 고른다.
 * 새 클립은 파일을 public/landing/에 넣고 CLIPS에 한 줄, 원본이 새로 생기면 SourceId·CREDITS에 한 줄, 편집기 판 순서는 HERO에 적는다.
 * 파일은 public/landing/<name>.{mp4,webm,jpg}(무음, 7~8초)에 있다. 모두 540x960이다(2배 화면에서 카드 폭 270px까지 선명).
 * 숏폼 원본 규칙은 docs/design/third-party-assets.md 5-1절(CC BY·CC0, 모르는 행인이 크게 나오는 장면은 빼기), 홍보 영상은 FLUX로 만든 가상 상품 사진으로 만든 것만 쓴다.
 * 숏폼 5편의 아래 자막은 원본 영어 말을 한국어로 옮긴 것이다(2026-12-18, 만든 방법은 landing-showcase.md 5절).
 * 2026-12-23: surfBelong·skiRun·xianBurger·xianDumpling은 바뀐 편집 규칙으로 다시 만든 편이다(키·파일 이름은 그대로, 내용은 landing-showcase.md 8절).
 * 2026-12-24: xianBurger는 다시 보강한 규칙의 자동 결과 그대로(훅 제목을 사람이 고치지 않음)로 바꿨다. surfBelong·skiRun·xianDumpling은 아직 2026-12-23 판(사람이 고친 훅 제목), skiMountain은 2026-12-18 판이다(landing-showcase.md 8절).
 * 새 클립을 넣을 때는 프레임을 뽑아 행인·로고를 보고 CREDITS에 원본과 라이선스를 적는다. 원본별 확인 근거는 docs/review-verification/landing-showcase.md.
 */
export type SourceId = "surf" | "ski" | "xian";

export const CREDITS: Record<SourceId, { title: string; author: string; url: string; license: string }> = {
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
  surfBelong: { name: "short-surf-belong", title: "가는 식당마다 텅 비어 있었어요", kind: "short", length: "0:24", source: "surf" },
  skiRun: { name: "short-ski-run", title: "정상에서 슬로프 맨 아래까지 내려가요", kind: "short", length: "0:19", source: "ski" },
  skiMountain: { name: "short-ski-mountain", title: "슬로베니아 기준으로 큰 산이라고?", kind: "short", length: "0:39", source: "ski" },
  xianBurger: { name: "short-xian-burger", title: "중국식 햄버거는 고기를 푹 졸여요", kind: "short", length: "0:30", source: "xian" },
  xianDumpling: { name: "short-xian-dumpling", title: "새벽 6시부터 현지인이 찾는 후라탕", kind: "short", length: "0:15", source: "xian" },
  latte: { name: "promo-latte-hook", title: "군밤 크림 라떼 홍보 영상", kind: "promo", length: "0:24" },
  latteScenes: { name: "promo-latte-scenes", title: "사진 넉 장으로 짠 장면", kind: "promo", length: "0:24" },
} satisfies Record<string, Clip>;

export const BADGES: Record<Clip["kind"], string[]> = {
  short: ["숏폼"],
  promo: ["홍보 영상", "AI 음성"],
};

/** 숏폼·릴스 화면 편집기 판(HeroDeck)의 미디어 빈 다섯 개(타임라인 왼쪽부터). 긴 원본에서 자른 숏폼만 둔다. */
export const HERO: Clip[] = [CLIPS.skiRun, CLIPS.xianBurger, CLIPS.surfBelong, CLIPS.skiMountain, CLIPS.xianDumpling];

/** 갤러리 카드 아래 한 줄: 남의 영상이면 원작자, 홍보 영상이면 가상 상품 표시. */
export const originOf = (c: Clip) => (c.source ? `원본 ${CREDITS[c.source].author}` : "가상 상품 · AI 예시");
