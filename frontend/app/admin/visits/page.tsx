import type { Metadata } from "next";
import { VisitsScreen } from "@/components/admin/VisitsScreen";

export const metadata: Metadata = { robots: { index: false, follow: false } };

export default function Page() {
  return <VisitsScreen />;
}
