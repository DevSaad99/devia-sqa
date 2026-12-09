"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { AlertCircle, LoaderCircle, RefreshCw, Sparkles } from "lucide-react";
import { ApiRequestError, getLatestRubric, rubricCriterionLabels, scoreIdeaVersions, type RubricRunRecord, type VersionRubricRecord } from "@/lib/api/client";
import { Card, Pill, button, primary } from "@/components/screen-states";

type RubricView = "compare" | "validation";

function scoreLabel(score: number | null): string {
  return score === null ? "Not enough information" : `${score} / 5`;
}

function VersionHeading({ score }: { score: VersionRubricRecord }) {
  return <div className="flex flex-wrap items-start justify-between gap-3"><div><h3 className="font-semibold">{score.version_kind === "original" ? "Original version" : `Confirmed version ${score.version_number}`}</h3><p className="mt-1 break-all text-xs text-slate-500">Version {score.version_number} · {score.version_id}</p></div><Pill tone={score.version_kind === "original" ? "slate" : "blue"}>{score.total_score === null ? "Not scored" : `${score.total_score} / 5`}</Pill></div>;
}

function CompareView({ run }: { run: RubricRunRecord }) {
  return <div className="space-y-5">
    <Card className="p-5"><div className="flex flex-wrap items-start justify-between gap-3"><div><h2 className="font-semibold">Version readiness comparison</h2><p className="mt-1 text-sm text-slate-600">{run.formula_description}</p></div><Pill tone="blue">{run.formula_version}</Pill></div><p className="mt-3 text-xs text-slate-500">These scores are assessments, not probabilities of success. The same formula and criteria are used for each saved version.</p></Card>
    {run.limitation && <Card role="status" className="border-amber-200 bg-amber-50 p-4 text-sm text-amber-950">{run.limitation}</Card>}
    <div className="grid gap-4 xl:grid-cols-2">{run.scores.map((version) => <Card key={version.version_id} className="p-5"><VersionHeading score={version} /><div className="mt-4 space-y-3">{version.criteria.map((criterion) => <div key={criterion.criterion} className="rounded-xl border border-slate-100 bg-slate-50/70 p-4"><div className="flex flex-wrap justify-between gap-2"><h4 className="text-sm font-semibold">{rubricCriterionLabels[criterion.criterion]}</h4><Pill tone={criterion.score === null ? "amber" : "blue"}>{scoreLabel(criterion.score)}</Pill></div><p className="mt-2 text-sm leading-6 text-slate-600">{criterion.explanation}</p><p className="mt-2 text-sm"><span className="font-medium">Could improve:</span> {criterion.what_improves}</p>{criterion.evidence_refs.length > 0 && <p className="mt-2 break-all text-xs text-slate-500">Evidence IDs: {criterion.evidence_refs.join(", ")}</p>}</div>)}</div><p className="mt-4 text-xs text-slate-500">Assessment by {version.provider_id ?? "unknown provider"} · {version.model_id ?? "unknown model"}</p>{version.limitations.length > 0 && <ul className="mt-3 list-disc space-y-1 pl-5 text-xs text-amber-800">{version.limitations.map((item, index) => <li key={`${version.version_id}-${index}`}>{item}</li>)}</ul>}</Card>)}</div>
    {run.scores.length === 0 && <Card className="p-5 text-sm text-slate-600">No version scores were saved for this run.</Card>}
  </div>;
}

function ValidationView({ run, ideaId }: { run: RubricRunRecord; ideaId: string }) {
  const versions = run.scores.filter((version) => version.validation_actions.length > 0);
  return <div className="space-y-5">
    <Card className="p-5"><h2 className="font-semibold">Assumption-linked validation actions</h2><p className="mt-1 text-sm text-slate-600">Each action identifies the assumption, a low-cost test, what to observe, and the next decision.</p></Card>
    {run.limitation && <Card role="status" className="border-amber-200 bg-amber-50 p-4 text-sm text-amber-950">{run.limitation}</Card>}
    {versions.map((version) => <section key={version.version_id} className="space-y-3"><div className="px-1"><h3 className="font-semibold">{version.version_kind === "original" ? "Original version" : `Confirmed version ${version.version_number}`}</h3><p className="mt-1 text-xs text-slate-500">Suggestions from {version.provider_id ?? "unknown provider"} · {version.model_id ?? "unknown model"}</p></div>{version.validation_actions.map((action, index) => <Card key={action.id} className="p-5 sm:p-6"><h4 className="font-semibold"><span className="mr-2 text-blue-700">{String(index + 1).padStart(2, "0")}</span>{action.assumption}</h4><dl className="mt-4 grid gap-x-4 gap-y-3 text-sm sm:grid-cols-[145px_minmax(0,1fr)]"><dt className="font-medium text-slate-500">Assumption</dt><dd>{action.assumption}</dd><dt className="font-medium text-slate-500">Low-cost test</dt><dd>{action.low_cost_test}</dd><dt className="font-medium text-slate-500">What to observe</dt><dd>{action.expected_observation}</dd><dt className="font-medium text-slate-500">Next decision</dt><dd>{action.next_decision}</dd>{action.evidence_refs.length > 0 && <><dt className="font-medium text-slate-500">Evidence IDs</dt><dd className="break-all">{action.evidence_refs.join(", ")}</dd></>}</dl><p className="mt-4 text-xs text-slate-400">Status: {action.status} · Any generated quantities are estimates.</p></Card>)}</section>)}
    {versions.length === 0 && <Card role="status" className="p-5 text-sm text-slate-600">No validation actions are saved. If the customer, goal, and an open assumption are known, rerun the rubric to request at least two practical actions. Add missing context before asking the system to suggest a test.</Card>}
    <Link href={`/ideas/${encodeURIComponent(ideaId)}/compare`} className={button}>View rubric comparison</Link>
  </div>;
}

export function RubricPanel({ ideaId, view }: { ideaId: string; view: RubricView }) {
  const [run, setRun] = useState<RubricRunRecord | null>(null);
  const [loading, setLoading] = useState(true);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setRun(await getLatestRubric(ideaId));
    } catch (caught) {
      if (caught instanceof ApiRequestError && caught.status === 404) setRun(null);
      else setError(caught instanceof ApiRequestError ? caught.message : "Saved rubric data could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, [ideaId]);

  useEffect(() => {
    let active = true;
    void getLatestRubric(ideaId).then((savedRun) => {
      if (active) setRun(savedRun);
    }).catch((caught: unknown) => {
      if (!active) return;
      if (caught instanceof ApiRequestError && caught.status === 404) setRun(null);
      else setError(caught instanceof ApiRequestError ? caught.message : "Saved rubric data could not be loaded.");
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [ideaId]);

  async function score() {
    setWorking(true);
    setError(null);
    try {
      setRun(await scoreIdeaVersions(ideaId, crypto.randomUUID()));
    } catch (caught) {
      setError(caught instanceof ApiRequestError ? caught.message : "Version scoring could not complete.");
    } finally {
      setWorking(false);
    }
  }

  if (loading) return <Card className="p-6" role="status">Loading saved rubric…</Card>;
  return <div className="space-y-5">
    {error && <Card role="alert" className="flex flex-wrap items-center justify-between gap-3 border-rose-200 bg-rose-50 p-4 text-sm text-rose-900"><span className="flex items-start gap-2"><AlertCircle size={17} className="mt-0.5 shrink-0" />{error}</span><button type="button" className={button} onClick={() => void reload()}><RefreshCw size={14} /> Reload</button></Card>}
    <Card className="flex flex-wrap items-center justify-between gap-4 p-5"><div><h2 className="font-semibold">{view === "compare" ? "Score saved versions" : "Refresh validation suggestions"}</h2><p className="mt-1 max-w-2xl text-sm text-slate-600">Scores use the current completed analysis and saved original and confirmed versions. No provider key is exposed to the browser.</p></div><button type="button" disabled={working} onClick={() => void score()} className={primary}>{working ? <LoaderCircle className="animate-spin" size={16} /> : <Sparkles size={16} />}{working ? "Scoring versions…" : run ? "Score versions again" : "Score saved versions"}</button></Card>
    {!run ? <Card role="status" className="p-5 text-sm text-slate-600">No rubric run is saved for the current analysis. Analyze the current draft first, then score its saved versions.</Card> : view === "compare" ? <CompareView run={run} /> : <ValidationView run={run} ideaId={ideaId} />}
  </div>;
}
