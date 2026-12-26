import type { Metadata } from "next";
import { AgentsScreen } from "@/components/admin/AgentsScreen";

export const metadata: Metadata = { robots: { index: false, follow: false } };

export default function Page() {
  return <AgentsScreen />;
}
