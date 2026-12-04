import type { Metadata, Viewport } from "next";
import { JetBrains_Mono } from "next/font/google";
import { SERVICE_DESCRIPTION, SERVICE_NAME } from "@/lib/brand";
import { THEME_KEY } from "@/lib/theme";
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
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f5f3ee" },
    { media: "(prefers-color-scheme: dark)", color: "#121110" },
  ],
};

// 첫 화면을 그리기 전에 테마를 정한다(깜빡임 방지). 저장한 값이 없으면 기기 설정을 따른다.
const THEME_INIT = `try{var t=localStorage.getItem("${THEME_KEY}");if(t!=="light"&&t!=="dark")t=matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light";document.documentElement.dataset.theme=t}catch(e){}`;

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
      <body className="min-h-dvh bg-bg text-fg antialiased">{children}</body>
    </html>
  );
}
