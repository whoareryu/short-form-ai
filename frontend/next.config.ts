import type { NextConfig } from "next";

// 전체 CSP. 2026-12-21부터 Report-Only로 위반만 브라우저 콘솔에 남기고, 2026-12-28에 강제로 바꾼다.
// 강제 전환은 아래 이름 하나를 "Content-Security-Policy"로 바꾸면 된다(정책 설명은 docs/design/frontend-screens.md 8절).
const CSP_HEADER = "Content-Security-Policy-Report-Only";

// 화면이 부르는 백엔드(빌드 때 값). 영상·사진은 R2 presigned URL로 브라우저가 직접 올리고 받는다.
const API_ORIGIN = new URL(process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000").origin;
const R2 = "https://*.r2.cloudflarestorage.com";
const FONT_CDN = "https://cdn.jsdelivr.net"; // Pretendard 글꼴 CSS·파일(app/layout.tsx)

const csp = [
  "default-src 'self'",
  // Next가 페이지마다 넣는 인라인 스크립트(청크 목록, RSC 데이터)는 hash로 미리 적을 수 없다.
  // nonce는 모든 화면을 동적 렌더링으로 만들어 정적 생성·CDN 캐시를 잃으므로 인라인을 허용한다(2026-12-21 결정).
  "script-src 'self' 'unsafe-inline'",
  // React style 속성(진행 막대 폭 등)이 많아 인라인 style은 허용한다.
  `style-src 'self' 'unsafe-inline' ${FONT_CDN}`,
  `font-src 'self' ${FONT_CDN}`,
  // blob:은 올리기 전 미리보기(URL.createObjectURL), data:는 Next 글꼴·이미지 자리 표시.
  `img-src 'self' blob: data: ${R2}`,
  `media-src 'self' blob: ${R2}`,
  `connect-src 'self' ${API_ORIGIN} ${R2}`,
  "object-src 'none'",
  "base-uri 'self'",
  // 구글·카카오 로그인은 form이 아니라 주소 이동(LoginScreen)이라 form-action에 넣지 않는다.
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

// 모든 응답에 붙이는 보안 머리말.
const securityHeaders = [
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
  { key: CSP_HEADER, value: csp },
];

// 모든 응답에 붙이는 보안 머리말. 전체 CSP는 인라인 스크립트 정리 뒤에 따로 정한다.
const securityHeaders = [
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];

const nextConfig: NextConfig = {
  reactStrictMode: true,
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
