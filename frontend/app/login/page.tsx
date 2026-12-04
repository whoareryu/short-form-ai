import { LoginScreen } from "@/components/screens/LoginScreen";

export default async function Page({ searchParams }: { searchParams: Promise<{ error?: string; next?: string }> }) {
  const { error, next } = await searchParams;
  // 다른 사이트로 보내는 주소는 받지 않는다(오픈 리다이렉트 방지).
  const safeNext = next?.startsWith("/") && !next.startsWith("//") ? next : "/";
  return <LoginScreen error={error} next={safeNext} />;
}
