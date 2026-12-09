export const demoStates = [
  "saved",
  "loading",
  "empty",
  "partial",
  "error",
  "paused",
  "resumed",
] as const;

export type DemoState = (typeof demoStates)[number];

export const demoStateLabels: Record<DemoState, string> = {
  saved: "Saved",
  loading: "Loading",
  empty: "Empty",
  partial: "Partial result",
  error: "Error",
  paused: "Paused",
  resumed: "Resumed",
};
