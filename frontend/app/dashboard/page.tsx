import type { Metadata } from "next";
import DashboardWorkspace from "@/components/workspace/DashboardWorkspace";
export const metadata: Metadata = { title: "Dashboard · RecruitAI" };
export default function DashboardPage() { return <DashboardWorkspace />; }
