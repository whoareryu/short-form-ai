import { LoginScreen } from "@/components/screens/LoginScreen";

export default async function Page({ searchParams }: { searchParams: Promise<{ error?: string; next?: string }> }) {
  const { error, next } = await searchParams;
  // 다른 사이트로 보내는 주소는 받지 않는다(오픈 리다이렉트 방지). 백엔드 safe_next와 같은 규칙이다.
  const safeNext =
    next?.startsWith("/") && !next.startsWith("//") && !next.includes("\\") && /^[\x20-\x7e]*$/.test(next) ? next : "/";
  return <LoginScreen error={error} next={safeNext} />;
}
