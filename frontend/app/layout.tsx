import type { Metadata, Viewport } from "next";
import { JetBrains_Mono } from "next/font/google";
import { VisitBeacon } from "@/components/VisitBeacon";
import { SERVICE_DESCRIPTION, SERVICE_NAME } from "@/lib/brand";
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
  themeColor: "#f5f4f0", // 밝은 화면 하나(paper 토큰)
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="ko" className={mono.variable} suppressHydrationWarning>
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
