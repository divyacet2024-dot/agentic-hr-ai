import WorkspacePage from "@/components/workspace/WorkspacePage";
export default async function JobPage({ params }: { params: Promise<{ id: string }> }) { const { id } = await params; return <WorkspacePage kind="job" id={id} />; }
