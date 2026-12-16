import type { Metadata } from "next";
import { IpRequestsScreen } from "@/components/admin/IpRequestsScreen";

export const metadata: Metadata = { robots: { index: false, follow: false } };

export default async function Page({ params }: { params: Promise<{ hash: string }> }) {
  const { hash } = await params;
  return <IpRequestsScreen hash={hash} />;
}
