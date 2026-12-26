import type { Metadata, Viewport } from "next";
import { Gasoek_One, JetBrains_Mono } from "next/font/google";
import { VisitBeacon } from "@/components/VisitBeacon";
import { SERVICE_DESCRIPTION, SERVICE_NAME } from "@/lib/brand";
import "./globals.css";

// 숫자·타임코드 JetBrains Mono. 제목·본문 Pretendard는 아래 <link>로 받는다.
const mono = JetBrains_Mono({ weight: ["400", "500", "600"], subsets: ["latin"], variable: "--font-jetbrains-mono" });
// 한글 제목체 Gasoek One(SIL OFL 1.1, 2026-12-27). 빌드 때 받아 자가 호스팅한다(CSP 'self'). 한글은 조각(unicode-range)으로 나뉘어
// 화면에 쓴 글자가 든 조각만 내려받는다. 큰 제목에만 쓰므로 미리 받지 않고(preload: false) 글꼴이 오기 전에는 Pretendard로 보인다(swap).
const display = Gasoek_One({ weight: "400", subsets: ["latin"], preload: false, display: "swap", variable: "--font-gasoek" });

export const metadata: Metadata = {
  title: SERVICE_NAME,
  description: SERVICE_DESCRIPTION,
  applicationName: SERVICE_NAME,
  openGraph: { title: SERVICE_NAME, description: SERVICE_DESCRIPTION, siteName: SERVICE_NAME },
};

export const viewport: Viewport = {
  themeColor: "#16171b", // 먹색 바탕
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="ko" className={`${mono.variable} ${display.variable}`} suppressHydrationWarning>
      <head>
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
