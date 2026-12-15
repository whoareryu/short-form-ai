import type { Metadata } from "next";
import { CustomersScreen } from "@/components/admin/CustomersScreen";

export const metadata: Metadata = { robots: { index: false, follow: false } };

export default function Page() {
  return <CustomersScreen />;
}
