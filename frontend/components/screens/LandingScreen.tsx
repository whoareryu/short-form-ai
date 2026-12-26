import { AppHeader } from "@/components/AppHeader";
import { FeatureRows } from "@/components/landing/FeatureRows";
import { HomeFaq } from "@/components/landing/HomeFaq";
import { HomeHero } from "@/components/landing/HomeHero";
import { LogoIntro } from "@/components/landing/LogoIntro";
import { ResultStrip } from "@/components/landing/ResultStrip";
import { Showcase } from "@/components/landing/Showcase";
import { SiteFooter } from "@/components/landing/SiteFooter";
import { UseCards } from "@/components/landing/UseCards";

/**
 * /(2026-12-27 개편 PR-B, 계획 docs/plans/site-redesign-2026-12.md 3.3): 히어로(큰 제목 + 올리기 칸) → 용도 카드 줄 → 큰 쇼케이스
 * → 기능 탭 + 좌우 교차(유일한 밝은 구간) → 결과물 갤러리 → 자주 묻는 질문 → 푸터(영상 출처 포함). 로그인 없이 볼 수 있다.
 */
export function LandingScreen() {
  return (
    <>
      <LogoIntro />
      <AppHeader light contained nav />
      <main id="main" className="scene flex flex-col overflow-x-clip bg-bg">
        <HomeHero />
        <UseCards />
        <Showcase />
        <FeatureRows />
        <ResultStrip />
        <HomeFaq />
      </main>
      <SiteFooter credits />
    </>
  );
}
