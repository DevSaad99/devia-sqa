"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, CalendarClock, CircleAlert, FilePlus2, Lightbulb, RefreshCw } from "lucide-react";
import { Card, Pill, button, primary } from "@/components/screen-states";
import { ApiRequestError, listIdeas, type IdeaRecord } from "@/lib/api/client";

function formatDate(value: string): string {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}

export function IdeasDashboard() {
  const [ideas, setIdeas] = useState<IdeaRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function loadIdeas() {
    setLoading(true);
    setError(null);
    try {
      setIdeas(await listIdeas());
    } catch (caught) {
      setError(caught instanceof ApiRequestError ? caught.message : "Ideas could not be loaded.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    void listIdeas().then((result) => {
      if (active) setIdeas(result);
    }).catch((caught) => {
      if (active) setError(caught instanceof ApiRequestError ? caught.message : "Ideas could not be loaded.");
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, []);

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        <Card className="p-5">
          <p className="text-sm font-medium text-slate-500">Saved ideas</p>
          <p className="mt-3 text-3xl font-semibold tracking-tight">{loading ? "—" : ideas.length}</p>
          <p className="mt-3 text-xs text-slate-500">Stored locally in the domain database</p>
        </Card>
        <Card className="p-5">
          <p className="text-sm font-medium text-slate-500">AI assessment</p>
          <p className="mt-3 text-3xl font-semibold tracking-tight">Available</p>
          <p className="mt-3 text-xs text-slate-500">Run from a saved idea when a provider is configured</p>
        </Card>
        <Card className="p-5">
          <p className="text-sm font-medium text-slate-500">Provider setup</p>
          <p className="mt-3 text-3xl font-semibold tracking-tight">Optional</p>
          <p className="mt-3 text-xs text-slate-500">Needed only for model analysis and public research</p>
        </Card>
      </div>

      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
          <div>
            <h2 className="font-semibold">Your ideas</h2>
            <p className="mt-1 text-sm text-slate-500">Saved drafts and their most recent edits</p>
          </div>
          <div className="flex gap-2">
            <button type="button" className={button} onClick={() => void loadIdeas()} disabled={loading}>
              <RefreshCw size={15} /> Refresh
            </button>
            <Link href="/ideas/new" className={primary}><FilePlus2 size={15} /> New idea</Link>
          </div>
        </div>

        {loading && <div className="px-5 py-8 text-sm text-slate-500" role="status">Loading saved ideas…</div>}

        {!loading && error && (
          <div className="m-5 flex items-start gap-3 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900" role="alert">
            <CircleAlert className="mt-0.5 shrink-0" size={17} />
            <div className="flex-1"><p className="font-semibold">Could not load your ideas</p><p className="mt-1">{error}</p></div>
            <button type="button" className={button} onClick={() => void loadIdeas()}>Try again</button>
          </div>
        )}

        {!loading && !error && ideas.length === 0 && (
          <div className="flex flex-col items-center px-6 py-14 text-center">
            <span className="rounded-2xl bg-blue-50 p-4 text-blue-700"><Lightbulb size={23} /></span>
            <h3 className="mt-4 font-semibold">No saved ideas yet</h3>
            <p className="mt-2 max-w-md text-sm leading-6 text-slate-500">Start with a title and description. Context can be saved as known, left unset, or marked “I’m not sure yet.”</p>
            <Link href="/ideas/new" className={`${primary} mt-5`}><FilePlus2 size={15} /> Create your first idea</Link>
          </div>
        )}

        {!loading && !error && ideas.length > 0 && (
          <ul className="divide-y divide-slate-100">
            {ideas.map((idea) => (
              <li key={idea.id} className="flex flex-wrap items-center justify-between gap-4 px-5 py-5">
                <div className="flex min-w-0 items-start gap-4">
                  <span className="rounded-xl bg-blue-50 p-3 text-blue-700"><Lightbulb size={19} /></span>
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="font-semibold">{idea.title}</h3>
                      <Pill tone="blue">{idea.status}</Pill>
                      {idea.idea_type && <Pill>{idea.idea_type}</Pill>}
                    </div>
                    <p className="mt-1 max-w-3xl text-sm text-slate-600">{idea.description}</p>
                    <p className="mt-3 flex items-center gap-1.5 text-xs text-slate-400"><CalendarClock size={13} /> Updated {formatDate(idea.updated_at)}</p>
                  </div>
                </div>
                <Link href={`/ideas/${encodeURIComponent(idea.id)}/edit`} className={`${button} ml-auto`}>
                  Reopen draft <ArrowRight size={15} />
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <p className="text-xs text-slate-500">Idea details are user-provided. AI assessments and sourced research are shown separately with their provenance.</p>
    </div>
  );
}
