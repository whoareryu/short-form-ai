import type { Metadata } from "next";
import { InsightsScreen } from "@/components/admin/InsightsScreen";

export const metadata: Metadata = { robots: { index: false, follow: false } };

export default function Page() {
  return <InsightsScreen />;
}
