import type { Metadata } from "next";
import { CustomerDetailScreen } from "@/components/admin/CustomerDetailScreen";

export const metadata: Metadata = { robots: { index: false, follow: false } };

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <CustomerDetailScreen id={id} />;
}
