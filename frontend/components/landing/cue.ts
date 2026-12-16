/**
 * 소개 화면 그림의 시간표. 전체 length초 동안 각 조각이 at초에 dur초 동안 나타나고, 끝까지 그대로 남는다(한 번만 재생한다).
 * 키프레임 문자열을 서버에서 만들어 <style>로 넣으므로 첫 화면부터 CSS 애니메이션으로 돈다(자바스크립트 없음).
 * 화면 밖에서는 PlayInView가 멈춰 두었다가 들어올 때 이어서 재생한다.
 * 원래 스타일(키프레임 밖)이 "다 나타난" 마지막 모습이라, 움직임 줄이기 설정(globals.css가 애니메이션을 끈다)에서는 그 정지 화면이 보인다.
 */
export type Cue = {
  name: string;
  at: number;
  dur: number;
  /** 나타나기 전 transform. "none"이면 제자리에서 흐려졌다 보인다. */
  from: string;
  /** false면 투명도는 그대로 두고 transform만 바뀐다(구간 채우기처럼). */
  fade?: boolean;
  ease?: string;
};

export const EASE_OUT = "cubic-bezier(0.23, 1, 0.32, 1)";

export const pct = (s: number, length: number) => `${Math.min(100, (s / length) * 100).toFixed(2)}%`;

export function cueCss({ name, at, dur, from, fade = true, ease = EASE_OUT }: Cue, length: number): string {
  return (
    `@keyframes ${name}{` +
    `0%,${pct(at, length)}{opacity:${fade ? 0 : 1};transform:${from};animation-timing-function:${ease}}` +
    `${pct(at + dur, length)},100%{opacity:1;transform:none}}`
  );
}

/** 요소의 style에 넣을 animation 값(한 번 재생, 앞뒤 채움). */
export const play = (name: string, length: number) => ({ animation: `${name} ${length}s 1 both` });
