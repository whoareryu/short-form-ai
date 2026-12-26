import type { Metadata } from "next";
import { PlanScreen } from "@/components/admin/PlanScreen";

export const metadata: Metadata = { robots: { index: false, follow: false } };

export default function Page() {
  return <PlanScreen />;
}
