export type ScreenKey =
  | "ideas"
  | "new-idea"
  | "overview"
  | "clarification"
  | "research"
  | "differentiation"
  | "debate"
  | "improvements"
  | "revision-review"
  | "compare"
  | "validation"
  | "models"
  | "activity";

export const screenTitles: Record<ScreenKey, string> = {
  ideas: "Ideas",
  "new-idea": "New idea",
  overview: "Idea overview",
  clarification: "Clarification",
  research: "Research",
  differentiation: "Differentiation",
  debate: "Finding discussion",
  improvements: "Improvements",
  "revision-review": "Revision review",
  compare: "Version comparison",
  validation: "Validation plan",
  models: "Model settings",
  activity: "Activity",
};

export function screenForPath(path: string): ScreenKey {
  if (path === "/ideas/new" || /^\/ideas\/[^/]+\/edit$/.test(path)) return "new-idea";
  if (path.endsWith("/clarification")) return "clarification";
  if (path.endsWith("/research")) return "research";
  if (path.endsWith("/differentiation")) return "differentiation";
  if (path.includes("/findings/")) return "debate";
  if (path.endsWith("/improvements")) return "improvements";
  if (path.endsWith("/revision-review")) return "revision-review";
  if (path.endsWith("/compare")) return "compare";
  if (path.endsWith("/validation")) return "validation";
  if (path.startsWith("/settings/models")) return "models";
  if (path.startsWith("/runs/")) return "activity";
  if (path.endsWith("/overview") || path === "/ideas/demo") return "overview";
  return "ideas";
}
