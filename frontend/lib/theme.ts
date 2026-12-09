/** 테마 선택을 저장하는 localStorage 키. layout.tsx의 초기화 스크립트와 ThemeToggle이 함께 쓴다. */
export const THEME_KEY = "cutpick-theme";

export type Theme = "light" | "dark";

/** 테마별 브라우저 막대 색(theme-color). 각 테마의 bg 토큰과 같다. */
export const THEME_COLOR: Record<Theme, string> = { dark: "#1b1c1f", light: "#eceef1" };

/** <html data-theme>와 theme-color 메타를 함께 바꾼다. */
export function applyTheme(theme: Theme) {
  document.documentElement.dataset.theme = theme;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", THEME_COLOR[theme]);
}
