import type { Metadata } from "next";
import { ResourcesScreen } from "@/components/admin/ResourcesScreen";

export const metadata: Metadata = { robots: { index: false, follow: false } };

export default function Page() {
  return <ResourcesScreen />;
}
