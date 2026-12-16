import type { Metadata, Viewport } from "next";
import { JetBrains_Mono } from "next/font/google";
import { VisitBeacon } from "@/components/VisitBeacon";
import { SERVICE_DESCRIPTION, SERVICE_NAME } from "@/lib/brand";
import { THEME_COLOR, THEME_KEY } from "@/lib/theme";
import "./globals.css";

// 숫자·타임코드 JetBrains Mono. 제목·본문 Pretendard는 아래 <link>로 받는다.
const mono = JetBrains_Mono({ weight: ["400", "500", "600"], subsets: ["latin"], variable: "--font-jetbrains-mono" });

export const metadata: Metadata = {
  title: SERVICE_NAME,
  description: SERVICE_DESCRIPTION,
  applicationName: SERVICE_NAME,
  openGraph: { title: SERVICE_NAME, description: SERVICE_DESCRIPTION, siteName: SERVICE_NAME },
};

export const viewport: Viewport = {
  themeColor: THEME_COLOR.dark,
};

// 첫 화면을 그리기 전에 테마를 정한다(깜빡임 방지). 저장한 값이 없으면 어두운 화면(편집실)이고 기기 설정은 따르지 않는다.
// 브라우저 막대 색(theme-color)도 고른 테마에 맞춘다.
const THEME_INIT = `try{var t=localStorage.getItem("${THEME_KEY}");if(t!=="light")t="dark";document.documentElement.dataset.theme=t;var m=document.querySelector('meta[name="theme-color"]');if(m)m.content=t==="light"?"${THEME_COLOR.light}":"${THEME_COLOR.dark}"}catch(e){}`;

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="ko" className={mono.variable} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT }} />
        <link
          rel="stylesheet"
          href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css"
        />
      </head>
      <body className="min-h-dvh text-fg antialiased">
        <VisitBeacon />
        {children}
      </body>
    </html>
  );
}
