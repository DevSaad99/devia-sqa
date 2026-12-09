"use client";

import { useState } from "react";
import Link from "next/link";
import {
  Activity, ArrowRight, Beaker, BookOpenCheck, Boxes, ChevronDown, CircleHelp,
  FileText, FlaskConical, Gauge, GitCompareArrows, Layers3, Lightbulb, Menu,
  MessageSquareText, PanelLeftClose, Search, Settings2, Sparkles, X,
} from "lucide-react";
import { ScreenContent } from "@/components/screen-content";
import type { DemoState } from "@/lib/demo-state";
import { screenTitles, type ScreenKey } from "@/lib/navigation";

const navGroups = [
  { title: "Workspace", items: [{ label: "Ideas", href: "/", screen: "ideas" as const, icon: Lightbulb }, { label: "New idea", href: "/ideas/new", screen: "new-idea" as const, icon: FileText }, { label: "Overview", href: "/ideas/demo/overview", screen: "overview" as const, icon: Gauge }] },
  { title: "Analysis", items: [{ label: "Clarification", href: "/ideas/demo/clarification", screen: "clarification" as const, icon: CircleHelp }, { label: "Research", href: "/ideas/demo/research", screen: "research" as const, icon: Search }, { label: "Differentiation", href: "/ideas/demo/differentiation", screen: "differentiation" as const, icon: GitCompareArrows }, { label: "Finding discussion", href: "/ideas/demo/findings/finding-1", screen: "debate" as const, icon: MessageSquareText }, { label: "Improvements", href: "/ideas/demo/improvements", screen: "improvements" as const, icon: Sparkles }, { label: "Revision review", href: "/ideas/demo/revision-review", screen: "revision-review" as const, icon: Layers3 }, { label: "Version comparison", href: "/ideas/demo/compare", screen: "compare" as const, icon: GitCompareArrows }, { label: "Validation", href: "/ideas/demo/validation", screen: "validation" as const, icon: FlaskConical }] },
  { title: "System", items: [{ label: "Model settings", href: "/settings/models", screen: "models" as const, icon: Settings2 }, { label: "Activity", href: "/runs/demo/activity", screen: "activity" as const, icon: Activity }] },
];

export function AppShell({ screen, ideaId, findingId, evaluationId, workflowEvaluationId }: { screen: ScreenKey; ideaId?: string; findingId?: string; evaluationId?: string; workflowEvaluationId?: string }) {
  const [state, setState] = useState<DemoState>("saved");
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const isLiveIdeaScreen = screen === "ideas" || screen === "new-idea" || Boolean(ideaId || evaluationId);
  const title = ideaId && screen === "new-idea" ? "Edit idea" : screenTitles[screen];

  return (
    <div className="min-h-screen bg-[#f5f7fa] text-slate-950">
      <a href="#main-content" className="sr-only z-[60] rounded-lg bg-white p-3 text-blue-800 focus:not-sr-only focus:fixed focus:left-4 focus:top-4">Skip to main content</a>
      {mobileNavOpen && <button aria-label="Close navigation" className="fixed inset-0 z-40 bg-slate-950/40 lg:hidden" onClick={() => setMobileNavOpen(false)} />}
      <aside className={`fixed inset-y-0 left-0 z-50 flex w-[272px] flex-col border-r border-slate-800 bg-[#101827] text-slate-300 transition-transform lg:translate-x-0 ${mobileNavOpen ? "translate-x-0" : "-translate-x-full invisible lg:visible"}`}>
        <div className="flex h-[76px] items-center justify-between border-b border-white/10 px-5">
          <Link href="/" className="flex items-center gap-3 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-400">
            <span className="grid size-9 place-items-center rounded-xl bg-blue-500 text-white"><Beaker size={20} /></span>
            <span><span className="block text-base font-bold tracking-wide text-white">DEVIA</span><span className="block text-[10px] uppercase tracking-[0.18em] text-slate-400">Idea workspace</span></span>
          </Link>
          <button aria-label="Close navigation" className="rounded-lg p-2 text-slate-400 hover:bg-white/10 lg:hidden" onClick={() => setMobileNavOpen(false)}><X size={18} /></button>
          <span className="hidden rounded-md border border-white/10 p-1.5 text-slate-500 lg:inline-flex"><PanelLeftClose size={15} /></span>
        </div>
        <div className="px-4 pt-5"><button type="button" className="flex w-full items-center gap-3 rounded-xl border border-white/10 bg-white/[0.04] p-3 text-left hover:bg-white/[0.07]"><span className="grid size-8 place-items-center rounded-lg bg-indigo-400/15 text-indigo-200"><Boxes size={16} /></span><span className="min-w-0 flex-1"><span className="block truncate text-xs font-semibold text-white">SQA workspace</span><span className="mt-0.5 block text-[11px] text-slate-400">Local prototype</span></span><ChevronDown size={14} className="text-slate-500" /></button></div>
        <nav aria-label="Main navigation" className="mt-5 flex-1 overflow-y-auto px-3 pb-4">
          {navGroups.map((group) => <div className="mb-5" key={group.title}><p className="mb-2 px-3 text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-500">{group.title}</p><ul className="space-y-1">{group.items.map((item) => {
            const Icon = item.icon;
            const active = item.screen === screen;
            const href = ideaId && item.href.startsWith("/ideas/demo/")
              ? item.href.replace("/ideas/demo", `/ideas/${encodeURIComponent(ideaId)}`)
              : item.href;
            return <li key={item.href}><Link aria-current={active ? "page" : undefined} href={href} onClick={() => setMobileNavOpen(false)} className={`flex items-center gap-3 rounded-lg px-3 py-2.5 text-[13px] transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-400 ${active ? "bg-blue-600 font-semibold text-white shadow-sm" : "text-slate-400 hover:bg-white/[0.06] hover:text-white"}`}><Icon size={17} strokeWidth={active ? 2.2 : 1.8} /><span className="flex-1">{item.label}</span>{active && <span className="size-1.5 rounded-full bg-blue-200" />}</Link></li>;
          })}</ul></div>)}
        </nav>
        <div className="border-t border-white/10 p-4"><div className="rounded-xl bg-white/[0.04] p-3"><p className="flex items-center gap-2 text-xs font-semibold text-white"><BookOpenCheck size={15} className="text-emerald-400" /> Local prototype</p><p className="mt-1.5 text-[11px] leading-5 text-slate-400">Idea drafts save locally. Analysis screens use clearly labeled sample content.</p></div><p className="mt-3 px-1 text-[10px] text-slate-600">DEVIA · Local SQA demo</p></div>
      </aside>

      <div className="min-h-screen lg:pl-[272px]">
        <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/90 backdrop-blur">
          <div className="flex min-h-[76px] items-center justify-between gap-4 px-4 sm:px-7 xl:px-10">
            <div className="flex min-w-0 items-center gap-3">
              <button aria-label="Open navigation" className="rounded-lg border border-slate-200 p-2.5 text-slate-600 hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 lg:hidden" onClick={() => setMobileNavOpen(true)}><Menu size={18} /></button>
          <div className="min-w-0"><p className="hidden text-[11px] font-medium text-slate-400 sm:block">DEVIA <span className="px-1">/</span> {evaluationId ? "Saved evaluation" : isLiveIdeaScreen ? "Local ideas" : "Campus Cart · sample"}</p><h1 className="truncate text-lg font-semibold tracking-tight sm:mt-0.5">{title}</h1></div>
            </div>
            <div className="flex shrink-0 items-center gap-2 sm:gap-3">
              {!isLiveIdeaScreen && <span className="hidden items-center gap-1.5 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-[11px] font-semibold text-amber-800 md:inline-flex"><span className="size-1.5 rounded-full bg-amber-500" /> Mock data</span>}
              {!isLiveIdeaScreen && <label className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-500 focus-within:ring-2 focus-within:ring-blue-100"><span className="hidden sm:inline">Preview state</span><select aria-label="Preview screen state" value={state} onChange={(event) => setState(event.target.value as DemoState)} className="max-w-[120px] bg-transparent font-semibold text-slate-700 outline-none"><option value="saved">Saved</option><option value="loading">Loading</option><option value="empty">Empty</option><option value="partial">Partial result</option><option value="error">Error</option><option value="paused">Paused</option><option value="resumed">Resumed</option></select></label>}
              <span aria-label="Prototype environment" className="hidden size-9 items-center justify-center rounded-full bg-slate-100 text-xs font-bold text-slate-600 sm:inline-flex">DV</span>
            </div>
          </div>
        </header>
        <main id="main-content" className="mx-auto max-w-[1500px] overflow-x-clip px-4 py-6 sm:px-7 sm:py-8 xl:px-10 xl:py-9">
          <div className="mb-6 flex flex-wrap items-end justify-between gap-3"><div><p className="text-xs font-semibold uppercase tracking-[0.14em] text-blue-700">Workspace</p><p className="mt-1 text-sm text-slate-500">A clear view of your idea, evidence, and next steps.</p></div><Link href="/ideas/new" className="hidden items-center gap-2 rounded-xl bg-blue-700 px-3.5 py-2.5 text-sm font-semibold text-white hover:bg-blue-800 sm:inline-flex"><Lightbulb size={16} /> New idea</Link></div>
          <ScreenContent screen={screen} state={state} ideaId={ideaId} findingId={findingId} evaluationId={evaluationId} workflowEvaluationId={workflowEvaluationId} />
          <footer className="mt-10 flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-5 text-xs text-slate-400"><span>{isLiveIdeaScreen ? "Saved ideas, analysis, and public research use the local backend." : "Demo content is illustrative and is not saved."}</span><Link href="/" className="inline-flex items-center gap-1 hover:text-slate-600">Back to ideas <ArrowRight size={13} /></Link></footer>
        </main>
      </div>
    </div>
  );
}
