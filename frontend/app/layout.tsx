import type { Metadata, Viewport } from "next";
import { Black_Han_Sans, JetBrains_Mono } from "next/font/google";
import { SERVICE_DESCRIPTION, SERVICE_NAME } from "@/lib/brand";
import "./globals.css";

// 제목 Black Han Sans(400만 있음) · 숫자·타임코드 JetBrains Mono. 본문 Pretendard는 아래 <link>로 받는다.
const head = Black_Han_Sans({ weight: "400", subsets: ["latin"], preload: false, variable: "--font-black-han-sans" });
const mono = JetBrains_Mono({ weight: ["400", "500", "600"], subsets: ["latin"], variable: "--font-jetbrains-mono" });

export const metadata: Metadata = {
  title: SERVICE_NAME,
  description: SERVICE_DESCRIPTION,
  applicationName: SERVICE_NAME,
  openGraph: { title: SERVICE_NAME, description: SERVICE_DESCRIPTION, siteName: SERVICE_NAME },
};

export const viewport: Viewport = { themeColor: "#121110" };

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="ko" className={`${head.variable} ${mono.variable}`}>
      <head>
        <link
          rel="stylesheet"
          href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css"
        />
      </head>
      <body className="min-h-dvh bg-bg text-fg antialiased">{children}</body>
    </html>
  );
}
