"use client";

import { useEffect, useState, type FormEvent } from "react";
import { AlertCircle, ExternalLink, LoaderCircle, Search } from "lucide-react";
import {
  ApiRequestError,
  getIdea,
  getLatestResearch,
  submitResearch,
  type ResearchRecord,
} from "@/lib/api/client";
import { Card, Pill, button, primary } from "@/components/screen-states";

function formatDate(value: string | null): string {
  if (!value) return "Date not provided";
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? value : date.toLocaleString();
}

export function ResearchPanel({ ideaId }: { ideaId: string }) {
  const [research, setResearch] = useState<ResearchRecord | null>(null);
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    void Promise.all([
      getIdea(ideaId),
      getLatestResearch(ideaId).catch((caught: unknown) => {
        if (caught instanceof ApiRequestError && caught.status === 404) return null;
        throw caught;
      }),
    ]).then(([idea, savedResearch]) => {
      if (!active) return;
      setQuery(`${idea.title} alternatives`);
      setResearch(savedResearch);
    }).catch((caught: unknown) => {
      if (active) setError(caught instanceof ApiRequestError ? caught.message : "Research could not be loaded.");
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [ideaId]);

  async function runSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setRunning(true);
    setError(null);
    try {
      setResearch(await submitResearch(ideaId, query, crypto.randomUUID()));
    } catch (caught) {
      setError(caught instanceof ApiRequestError ? caught.message : "The search request could not be completed.");
    } finally {
      setRunning(false);
    }
  }

  if (loading) return <Card className="p-6" role="status">Loading saved research…</Card>;

  return (
    <div className="space-y-5">
      <Card className="p-5 sm:p-7">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-3xl">
            <Pill tone="blue">Public sources · Tavily</Pill>
            <h2 className="mt-3 text-xl font-semibold">Research comparable ideas</h2>
            <p className="mt-2 text-sm leading-6 text-slate-600">
              Search results are candidates for review, not automatically direct competitors. An empty result means only that no sources were found in this search.
            </p>
          </div>
          <Pill>Provider key stays on the backend</Pill>
        </div>
        <form onSubmit={(event) => void runSearch(event)} className="mt-5 flex flex-col gap-3 sm:flex-row">
          <label className="min-w-0 flex-1">
            <span className="sr-only">Public research query</span>
            <input
              required minLength={3} maxLength={500} value={query}
              onChange={(event) => setQuery(event.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-3 text-sm outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100"
              placeholder="Describe a public search query"
            />
          </label>
          <button type="submit" disabled={running || query.trim().length < 3} className={primary}>
            {running ? <LoaderCircle className="animate-spin" size={16} /> : <Search size={16} />}
            {running ? "Searching public sources…" : "Search sources"}
          </button>
        </form>
        {running && <p className="mt-3 text-sm text-slate-500" role="status">Searching public sources and saving returned evidence.</p>}
      </Card>

      {error && <div role="alert" className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900"><AlertCircle size={17} className="mt-0.5 shrink-0" />{error}</div>}

      {!research && !error && (
        <Card className="p-6 text-sm leading-6 text-slate-600" role="status">
          No research has been saved for this idea yet. Submit a focused search to review public source candidates.
        </Card>
      )}

      {research && (
        <Card className={`p-5 ${research.status === "partial" || research.status === "unavailable" ? "border-amber-200 bg-amber-50" : ""}`} role="status">
          <div className="flex flex-wrap items-center gap-2">
            <Pill tone={research.status === "completed" ? "green" : research.status === "empty" ? "slate" : "amber"}>{research.status.replaceAll("_", " ")}</Pill>
            <Pill>{research.sources.length} source{research.sources.length === 1 ? "" : "s"} saved</Pill>
            {research.duplicate_count > 0 && <Pill>{research.duplicate_count} duplicate result{research.duplicate_count === 1 ? "" : "s"} merged</Pill>}
            {research.rejected_count > 0 && <Pill tone="amber">{research.rejected_count} unsafe result{research.rejected_count === 1 ? "" : "s"} omitted</Pill>}
          </div>
          <p className="mt-3 text-sm leading-6 text-slate-700">{research.message}</p>
          {research.contradictory_evidence_visible && <p className="mt-2 text-sm font-medium text-amber-900">Sources have conflicting signals for a linked finding. Review the excerpts individually.</p>}
          <p className="mt-2 text-xs text-slate-500">Budget: {research.budgets.searches_remaining ?? "—"} searches remaining · {research.budgets.pages_used ?? 0}/{research.budgets.pages_limit ?? "—"} pages used</p>
        </Card>
      )}

      {research?.sources.map((source) => (
        <Card key={`${source.id}:${source.content_sha256}`} className="p-5 sm:p-6">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <h3 className="font-semibold">{source.title || new URL(source.canonical_url).hostname}</h3>
              <p className="mt-1 break-all text-xs text-slate-500">{new URL(source.canonical_url).hostname} · {source.provider}</p>
            </div>
            <div className="flex flex-wrap gap-2">
              <Pill tone={source.freshness_status === "fresh" ? "green" : "amber"}>{source.freshness_status}</Pill>
              <Pill tone={source.extraction_status === "extracted" ? "blue" : "amber"}>{source.extraction_status.replaceAll("_", " ")}</Pill>
            </div>
          </div>
          <dl className="mt-4 grid gap-3 border-y border-slate-100 py-3 text-xs sm:grid-cols-2">
            <div><dt className="text-slate-400">Retrieved</dt><dd className="mt-1 text-slate-700">{formatDate(source.retrieved_at)}</dd></div>
            <div><dt className="text-slate-400">Published</dt><dd className="mt-1 text-slate-700">{formatDate(source.published_at)}</dd></div>
          </dl>
          <blockquote className="mt-4 whitespace-pre-wrap break-words border-l-2 border-blue-200 pl-4 text-sm leading-6 text-slate-700">{source.excerpt}</blockquote>
          {source.finding_ids.length > 0 && <div className="mt-4 flex flex-wrap gap-2">{Object.entries(source.evidence_statuses).map(([id, status]) => <Pill key={id} tone={status === "contradicting" ? "rose" : status === "supporting" ? "green" : "amber"}>Finding evidence · {status}</Pill>)}</div>}
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
            <p className="text-xs text-slate-500">{source.extraction_status === "extracted" ? "Extracted page text" : "Search excerpt only; page text was not verified"} · SHA-256 {source.content_sha256.slice(0, 12)}…</p>
            <a href={source.original_url} target="_blank" rel="noopener noreferrer" className={button}>Open original source <ExternalLink size={14} /></a>
          </div>
        </Card>
      ))}
    </div>
  );
}
