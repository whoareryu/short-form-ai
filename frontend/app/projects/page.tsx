import type { Metadata } from "next";
import { ProjectsScreen } from "@/components/screens/ProjectsScreen";

export const metadata: Metadata = { robots: { index: false, follow: false } };

export default function Page() {
  return <ProjectsScreen />;
}
