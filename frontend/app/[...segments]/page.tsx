import { AppShell } from "@/components/app-shell";
import { screenForPath } from "@/lib/navigation";

export const instant = false;

export default async function WorkspacePage({ params, searchParams }: PageProps<"/[...segments]">) {
  const [{ segments }, query] = await Promise.all([params, searchParams]);
  const path = `/${segments.join("/")}`;
  const ideaId = segments.length === 3
    && segments[0] === "ideas"
    && segments[1] !== "demo"
    && ["edit", "clarification", "overview", "research", "differentiation", "improvements", "revision-review", "compare", "validation"].includes(segments[2])
    ? segments[1]
    : segments.length === 4
      && segments[0] === "ideas"
      && segments[1] !== "demo"
      && segments[2] === "findings"
      ? segments[1]
      : undefined;
  const findingId = segments.length === 4
    && segments[0] === "ideas"
    && segments[1] !== "demo"
    && segments[2] === "findings"
    ? segments[3]
    : undefined;
  const evaluationId = segments.length === 3
    && segments[0] === "runs"
    && segments[1] !== "demo"
    && segments[2] === "activity"
    ? segments[1]
    : undefined;
  const workflowEvaluationId = typeof query.evaluationId === "string" ? query.evaluationId : undefined;
  return <AppShell screen={screenForPath(path)} ideaId={ideaId} findingId={findingId} evaluationId={evaluationId} workflowEvaluationId={workflowEvaluationId} />;
}
