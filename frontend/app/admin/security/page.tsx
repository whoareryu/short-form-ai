import type { Metadata } from "next";
import { SecurityScreen } from "@/components/admin/SecurityScreen";

export const metadata: Metadata = { robots: { index: false, follow: false } };

export default function Page() {
  return <SecurityScreen />;
}
