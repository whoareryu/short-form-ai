/**
 * 소개 화면 그림의 시간표. 한 바퀴(loop초) 안에서 각 조각이 at초에 dur초 동안 나타나 머물다가 끝에 함께 사라진다.
 * 키프레임 문자열을 서버에서 만들어 <style>로 넣으므로 첫 화면부터 CSS 애니메이션으로 돈다(자바스크립트 없음).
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

const pct = (s: number, loop: number) => `${Math.min(100, (s / loop) * 100).toFixed(2)}%`;

/** 사라짐은 out[0]초에 시작해 out[1]초에 끝난다. */
export function cueCss({ name, at, dur, from, fade = true, ease = EASE_OUT }: Cue, loop: number, out: [number, number]): string {
  return (
    `@keyframes ${name}{` +
    `0%,${pct(at, loop)}{opacity:${fade ? 0 : 1};transform:${from};animation-timing-function:${ease}}` +
    `${pct(at + dur, loop)},${pct(out[0], loop)}{opacity:1;transform:none;animation-timing-function:ease}` +
    `${pct(out[1], loop)},100%{opacity:0;transform:none}}`
  );
}

/** 요소의 style에 넣을 animation 값. */
export const play = (name: string, loop: number) => ({ animation: `${name} ${loop}s infinite both` });
