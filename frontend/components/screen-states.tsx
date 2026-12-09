import { AlertCircle, BookmarkCheck, CircleHelp, LoaderCircle, Pause, Play } from "lucide-react";
import type { HTMLAttributes, ReactNode } from "react";
import type { DemoState } from "@/lib/demo-state";

export const card = "rounded-2xl border border-slate-200 bg-white shadow-sm shadow-slate-950/[0.02]";
export const button = "inline-flex items-center justify-center gap-2 rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm font-medium text-slate-700 transition hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 focus-visible:ring-offset-2";
export const primary = "inline-flex items-center justify-center gap-2 rounded-xl bg-blue-700 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-blue-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 focus-visible:ring-offset-2";

export function Card({ children, className = "", ...props }: HTMLAttributes<HTMLElement>) {
  return <section className={`${card} ${className}`} {...props}>{children}</section>;
}

export function Pill({ children, tone = "slate" }: { children: ReactNode; tone?: "slate" | "blue" | "green" | "amber" | "rose" }) {
  const tones = { slate: "bg-slate-100 text-slate-600", blue: "bg-blue-50 text-blue-700", green: "bg-emerald-50 text-emerald-700", amber: "bg-amber-50 text-amber-800", rose: "bg-rose-50 text-rose-700" };
  return <span className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium ${tones[tone]}`}>{children}</span>;
}

export function ScreenState({ state, children }: { state: DemoState; children: ReactNode }) {
  if (state === "loading") return <div aria-busy="true" aria-label="Loading sample screen" className="space-y-5"><div className="grid gap-4 sm:grid-cols-3">{[1, 2, 3].map((n) => <div key={n} className={`${card} h-32 animate-pulse bg-slate-100`} />)}</div><Card className="space-y-4 p-6"><div className="h-5 w-48 animate-pulse rounded bg-slate-200" /><div className="h-4 animate-pulse rounded bg-slate-100" /><div className="h-4 w-4/5 animate-pulse rounded bg-slate-100" /></Card><span className="sr-only">Loading demo content</span></div>;
  if (state === "empty") return <Card className="flex min-h-72 flex-col items-center justify-center px-6 py-12 text-center"><div className="mb-4 rounded-2xl bg-blue-50 p-3 text-blue-700"><CircleHelp size={24} /></div><h2 className="text-lg font-semibold">Nothing here yet</h2><p className="mt-2 max-w-md text-sm leading-6 text-slate-500">This is an empty state preview. Screens use illustrative content only in Phase 1.</p><button type="button" className={`${primary} mt-5`}>Create sample</button></Card>;
  if (state === "error") return <div role="alert" className="rounded-2xl border border-rose-200 bg-rose-50 p-6"><div className="flex items-center gap-2 font-semibold text-rose-900"><AlertCircle size={18} /> Could not load this sample view</div><p className="mt-2 text-sm leading-6 text-rose-800">Preview error state. No request failed and nothing needs retrying.</p><button type="button" className={`${button} mt-4`}><LoaderCircle size={15} /> Retry preview</button></div>;

  const banners: Partial<Record<DemoState, { text: string; style: string; icon: ReactNode }>> = {
    saved: { text: "Saved in this demo view. Nothing has been sent to a backend.", style: "border-emerald-200 bg-emerald-50 text-emerald-800", icon: <BookmarkCheck size={16} /> },
    partial: { text: "Partial sample result: some evidence is marked for review.", style: "border-amber-200 bg-amber-50 text-amber-900", icon: <AlertCircle size={16} /> },
    paused: { text: "Demo run paused for user input. Choose Resumed above to preview the return state.", style: "border-violet-200 bg-violet-50 text-violet-900", icon: <Pause size={16} /> },
    resumed: { text: "Demo run resumed. This preview does not start or recover a real job.", style: "border-blue-200 bg-blue-50 text-blue-900", icon: <Play size={16} /> },
  };
  const banner = banners[state];
  return <>{banner && <div role="status" className={`mb-5 flex items-start gap-3 rounded-xl border px-4 py-3 text-sm ${banner.style}`}>{banner.icon}<p>{banner.text}</p></div>}{children}</>;
}

export function SectionHeading({ title, detail }: { title: string; detail?: string }) {
  return <div className="mb-4"><h2 className="text-base font-semibold text-slate-950">{title}</h2>{detail && <p className="mt-1 text-sm text-slate-500">{detail}</p>}</div>;
}
