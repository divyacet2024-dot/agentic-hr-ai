import WorkspacePage from "@/components/workspace/WorkspacePage";
export default async function InterviewDetailPage({ params }: { params: Promise<{ id: string }> }) { const { id } = await params; return <WorkspacePage kind="interview" id={id} />; }
