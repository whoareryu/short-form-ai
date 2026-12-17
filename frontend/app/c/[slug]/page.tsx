import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { CATEGORIES, categoryOf } from "@/components/landing/categories";
import { CategoryScreen } from "@/components/screens/CategoryScreen";
import { SERVICE_NAME } from "@/lib/brand";

// 카테고리는 넷뿐이라 빌드 때 모두 만들고, 그 밖의 주소는 404다.
export const dynamicParams = false;

export function generateStaticParams() {
  return CATEGORIES.map((c) => ({ slug: c.slug }));
}

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }): Promise<Metadata> {
  const c = categoryOf((await params).slug);
  return c ? { title: `${c.name} · ${SERVICE_NAME}`, description: c.line } : {};
}

export default async function Page({ params }: { params: Promise<{ slug: string }> }) {
  const c = categoryOf((await params).slug);
  if (!c) notFound();
  return <CategoryScreen c={c} />;
}
