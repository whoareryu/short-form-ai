import { SERVICE_NAME } from "@/lib/brand";

/** 이 탭에서 로고 인트로를 이미 봤는지 적는 sessionStorage 키(값은 서버로 보내지 않는다). */
const SEEN_KEY = "cutpick.logoIntro";

/**
 * 그리기 전에 도는 인라인 스크립트. 이 탭에서 처음이고 움직임 줄이기 설정이 아니면 <html data-logo-intro="play">로 판을 띄우고,
 * 1.4초 뒤나 누르기·키 입력에 바로 "done"으로 내린다. React 번들에 기대지 않아 번들이 늦거나 실패해도 판이 남지 않는다.
 */
const INIT = `try{var d=document.documentElement,k="${SEEN_KEY}";if(!sessionStorage.getItem(k)&&!matchMedia("(prefers-reduced-motion: reduce)").matches){sessionStorage.setItem(k,"1");d.dataset.logoIntro="play";var e=function(){if(d.dataset.logoIntro==="play")d.dataset.logoIntro="done";removeEventListener("pointerdown",e,true);removeEventListener("keydown",e,true)};addEventListener("pointerdown",e,true);addEventListener("keydown",e,true);setTimeout(e,1400)}}catch(x){}`;

/**
 * 첫 화면 로고 인트로(2026-12-27, 예전 7초 소개 영상을 대신한다). 세션당 한 번, 1.35초 동안 CutPick 로고만 보여 주고 사라진다.
 * 로고 두 조각이 위아래에서 들어와 어긋나게 잘리고 이름이 드러난다. 장식이라 화면 읽기 도구에는 숨기고, 뒤의 첫 화면은 그대로 그려진다.
 * 모양과 시간은 globals.css의 logo-intro·li-* 규칙. 첫 화면 맨 앞(헤더보다 먼저)에 둔다.
 */
export function LogoIntro() {
  return (
    <>
      <script dangerouslySetInnerHTML={{ __html: INIT }} />
      <div aria-hidden="true" className="logo-intro fixed inset-0 z-[100] items-center justify-center bg-night">
        <span className="flex items-center gap-5 md:gap-6">
          <span className="relative h-[60px] w-[33px] flex-none md:h-[76px] md:w-[42px]">
            <span className="li-top absolute inset-0 bg-brand [clip-path:polygon(0_0,100%_0,100%_30%,0_54%)]" />
            <span className="li-bot absolute inset-0 translate-x-[7px] bg-brand [clip-path:polygon(0_66%,100%_42%,100%_100%,0_100%)]" />
          </span>
          <span className="li-word font-head text-[44px] font-bold tracking-[-0.03em] text-fg md:text-[60px]">{SERVICE_NAME}</span>
        </span>
      </div>
    </>
  );
}
