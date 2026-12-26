/** 첫 화면 인트로를 그리기 전에 정하는 인라인 스크립트(IntroPlayer)와 그 저장소 키. */
export const SEEN_KEY = "cutpick.introSeen";

/**
 * LandingScreen이 <script>로 넣는다. JS가 없으면 data-intro가 없어 스플래시는 숨는다.
 * 번들이 못 오거나 하이드레이션이 실패하면 건너뛰기가 먹지 않아 화면 전체가 덮인 채 남으므로, 6초 안에 IntroSplash가 붙지 않으면(data-intro-live 없음) 스플래시를 내린다.
 */
export const INTRO_INIT = `try{var d=document.documentElement;d.dataset.intro=sessionStorage.getItem("${SEEN_KEY}")||matchMedia("(prefers-reduced-motion: reduce)").matches?"done":"play";setTimeout(function(){if(d.dataset.intro==="play"&&!d.dataset.introLive)d.dataset.intro="done"},6000)}catch(e){}`;
