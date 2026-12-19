import { CLIPS, type Clip } from "@/components/landing/media";

/**
 * 위쪽 메뉴와 첫 화면의 카테고리 넷. 메뉴 순서, 카테고리 화면(/c/<slug>) 글, 예시 영상을 바꿀 때는 이 파일만 고친다.
 * ready: 지금 엔진으로 만들 수 있으면 true이고 href(기존 흐름)로 보낸다. false면 화면은 설명과 "준비 중"만 보이고 올리기 단추를 두지 않는다.
 * clips: ready면 이 카테고리로 만든 결과물(아직 없으면 빈 목록, 받게 될 구성 그림을 대신 보인다), 준비 중이면 "지금은 숏폼으로 먼저" 예시(숏폼으로 만든 것이라고 적어 보인다).
 */
export type CategorySlug = "shorts" | "marketing" | "vlog" | "travel";

export type Category = {
  slug: CategorySlug;
  name: string;
  /** 타일 한 줄 */
  line: string;
  /** 카테고리 화면 제목(줄바꿈은 \n) */
  title: string;
  desc: string;
  /** 올리는 것 */
  input: string;
  /** 받는 영상 */
  video: string;
  /** 받는 글 */
  text: string;
  ready: boolean;
  href?: "/video" | "/photo" | "/travel" | "/vlog";
  cta?: string;
  /** 타일에 틀 영상(없으면 준비 중 그림) */
  cover?: Clip;
  clips: Clip[];
};

export const CATEGORIES: Category[] = [
  {
    slug: "shorts",
    name: "숏폼·릴스",
    line: "긴 영상 하나를 세로 숏폼 여러 편으로",
    title: "긴 영상은 그대로 두고,\n볼 만한 구간만 숏폼으로",
    desc: "AI가 이야기 흐름을 보고 구간을 2~5개 골라 9:16으로 다시 잡고 자막을 입혀요. 주인공이 아닌 얼굴은 기본으로 흐리게 가려요.",
    input: "긴 영상 하나 (30분 · 1080p 이하)",
    video: "9:16 숏폼 2~5편, 자막 포함",
    text: "숏폼마다 첫 화면 제목과 자막. 결과 화면에서 고칠 수 있어요.",
    ready: true,
    href: "/video",
    cta: "숏폼 편집하기",
    cover: CLIPS.surfBelong,
    clips: [CLIPS.surfBelong, CLIPS.xianBurger, CLIPS.skiRun, CLIPS.xianDumpling, CLIPS.skiMountain],
  },
  {
    slug: "marketing",
    name: "마케팅 영상",
    line: "상품 사진 몇 장으로 홍보 영상 한 편",
    title: "사진 몇 장과 두 줄 설명이면\n홍보 영상이 나와요",
    desc: "상품이나 가게 사진과 짧은 설명을 주면 장면을 짜서 문구, 배경음악, AI 음성을 넣은 세로 영상을 만들어요. 사진과 설명에 없는 내용은 지어내지 않아요.",
    input: "사진 1~5장과 한두 줄 설명",
    video: "15~30초 세로 홍보 영상 한 편",
    text: "장면마다 들어가는 홍보 문구와 AI 음성으로 읽는 글",
    ready: true,
    href: "/photo",
    cta: "홍보 영상 만들기",
    cover: CLIPS.latte,
    clips: [CLIPS.latte, CLIPS.latteScenes],
  },
  {
    slug: "vlog",
    name: "브이로그",
    line: "하루 찍은 조각들을 영상과 일기로",
    title: "하루 동안 찍은 조각을\n브이로그와 일기로",
    desc: "그날 찍은 짧은 영상 여러 개를 올리면 찍은 순서대로 이어 붙인 브이로그 한 편과, 아침·낮·저녁으로 정리한 그날의 일기를 함께 드려요. 위치는 기본으로 쓰지 않고, 주인공이 아닌 얼굴은 기본으로 흐리게 가려요.",
    input: "하루 동안 찍은 짧은 영상 3~20개(사진을 섞어도 돼요)와 메모(선택)",
    video: "찍은 순서대로 이은 15~60초 세로 브이로그, 배경음악 포함",
    text: "시간대별 일기와 함께 올릴 글. 결과 화면에서 복사할 수 있어요.",
    ready: true,
    href: "/vlog",
    cta: "브이로그 만들기",
    clips: [],
  },
  {
    slug: "travel",
    name: "여행일지",
    line: "여행 사진을 영상과 여행 일기로",
    title: "여행에서 찍은 사진을\n영상 한 편과 여행 일기로",
    desc: "여행 사진·짧은 영상과 메모를 올리면 찍은 순서대로 이은 여행 영상과, 날짜별로 정리한 여행 일기를 함께 드려요. 위치는 도시 이름만 쓰고, 주인공이 아닌 얼굴은 기본으로 흐리게 가려요.",
    input: "여행 사진·짧은 영상 3~20개와 짧은 메모",
    video: "찍은 순서대로 이은 15~60초 세로 영상, 배경음악 포함",
    text: "날짜별 여행 일기와 함께 올릴 글. 결과 화면에서 복사할 수 있어요.",
    ready: true,
    href: "/travel",
    cta: "여행일지 만들기",
    clips: [],
  },
];

export const categoryOf = (slug: string) => CATEGORIES.find((c) => c.slug === slug);
