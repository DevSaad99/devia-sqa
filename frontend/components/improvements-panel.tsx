"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AlertCircle, Check, LoaderCircle, Pencil, Plus, RotateCcw, X } from "lucide-react";
import { ApiRequestError, createRevisionDraft, generateImprovements, getImprovements, listIdeaVersions, saveImprovementDecision, type ImprovementBatchRecord, type ImprovementRecord } from "@/lib/api/client";
import { Card, Pill, button, primary } from "@/components/screen-states";

export function ImprovementsPanel({ ideaId }: { ideaId: string }) {
  const router = useRouter();
  const [batch, setBatch] = useState<ImprovementBatchRecord | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [edits, setEdits] = useState<Record<string, string>>({});

  useEffect(() => {
    let active = true;
    void getImprovements(ideaId).then((loaded) => { if (active) setBatch(loaded); }).catch((caught: unknown) => {
      if (!active || (caught instanceof ApiRequestError && caught.status === 404)) return;
      setError(caught instanceof ApiRequestError ? caught.message : "Improvement suggestions could not be loaded.");
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [ideaId]);

  async function generate() {
    setBusyId("generate");
    setError(null);
    setNotice(null);
    try {
      setBatch(await generateImprovements(ideaId, crypto.randomUUID()));
    } catch (caught) {
      setError(caught instanceof ApiRequestError ? caught.message : "Improvement suggestions could not be generated.");
    } finally {
      setBusyId(null);
    }
  }

  async function decide(item: ImprovementRecord, decision: "accepted" | "rejected" | "edited") {
    setBusyId(item.id);
    setError(null);
    try {
      const updated = await saveImprovementDecision(item.id, decision, decision === "edited" ? edits[item.id] ?? "" : null, item.decision?.revision_number ?? 0);
      setBatch((current) => current ? { ...current, improvements: current.improvements.map((entry) => entry.id === item.id ? updated : entry) } : current);
      setNotice(`Saved ${decision} decision for “${item.title}”.`);
    } catch (caught) {
      setError(caught instanceof ApiRequestError ? caught.message : "Improvement decision could not be saved.");
    } finally {
      setBusyId(null);
    }
  }

  async function createRevision() {
    if (!batch) return;
    setBusyId("revision");
    setError(null);
    try {
      const selected = batch.improvements.flatMap((item) => item.decision && ["accepted", "edited"].includes(item.decision.decision) ? [item.decision.id] : []);
      if (selected.length === 0) {
        setError("Accept or edit at least one suggestion before creating a revision draft.");
        return;
      }
      const versions = await listIdeaVersions(ideaId);
      const base = [...versions].sort((a, b) => b.version_number - a.version_number)[0];
      if (!base) throw new Error("Save an idea version before creating a revision.");
      await createRevisionDraft(ideaId, crypto.randomUUID(), base.id, selected);
      setNotice("A review draft was created from the selected accepted and edited suggestions.");
      router.push(`/ideas/${encodeURIComponent(ideaId)}/revision-review`);
    } catch (caught) {
      setError(caught instanceof ApiRequestError ? caught.message : caught instanceof Error ? caught.message : "Revision draft could not be created.");
    } finally {
      setBusyId(null);
    }
  }

  if (loading) return <Card className="p-6" role="status">Loading saved improvements…</Card>;

  return <div className="space-y-5">
    <Card className="flex flex-wrap items-start justify-between gap-4 p-5 sm:p-6"><div className="max-w-3xl"><Pill tone="blue">Finding-linked proposals</Pill><h2 className="mt-3 text-xl font-semibold">Improve the idea with explicit choices</h2><p className="mt-2 text-sm leading-6 text-slate-600">Suggestions are generated from the current analysis and linked findings. Accept, reject, or edit each one. Only accepted and edited suggestions can enter a revision draft.</p></div><button type="button" onClick={() => void generate()} disabled={busyId !== null} className={primary}>{busyId === "generate" ? <LoaderCircle className="animate-spin" size={16} /> : <RotateCcw size={16} />}{batch ? "Generate another set" : "Generate suggestions"}</button></Card>
    {error && <div role="alert" className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900"><AlertCircle size={17} className="mt-0.5 shrink-0" />{error}</div>}
    {notice && <div role="status" className="rounded-xl border border-blue-200 bg-blue-50 p-3 text-sm text-blue-900">{notice}</div>}
    {batch?.status === "waiting_for_provider" && <Card role="status" className="border-amber-200 bg-amber-50 p-5"><h3 className="font-semibold">Waiting for model setup</h3><p className="mt-2 text-sm leading-6 text-amber-900">{batch.limitation}</p><Link href="/settings/models" className={`${button} mt-3`}>Review model settings</Link></Card>}
    {batch?.status === "failed" && <Card role="alert" className="border-rose-200 bg-rose-50 p-5"><h3 className="font-semibold">Suggestions did not complete</h3><p className="mt-2 text-sm leading-6 text-rose-900">{batch.limitation}</p></Card>}
    {batch?.limitation && batch.status === "completed" && <Card role="status" className="p-4 text-sm text-slate-600">{batch.limitation}</Card>}
    {!batch && !error && <Card role="status" className="p-6 text-sm text-slate-600">No suggestions have been saved. Generate them after running analysis on this draft.</Card>}
    {batch?.improvements.map((item) => <Card key={item.id} className="p-5 sm:p-6"><div className="flex flex-wrap items-center gap-2"><Pill tone="blue">{item.decision?.decision ?? "Awaiting decision"}</Pill><Pill>{item.provenance.provider_id ? `${String(item.provenance.provider_id)} · ${String(item.provenance.model_id)}` : "AI assessment"}</Pill></div><h3 className="mt-3 text-lg font-semibold">{item.title}</h3><p className="mt-2 text-sm leading-6 text-slate-700">{item.proposed_change}</p><dl className="mt-4 grid gap-3 border-t border-slate-100 pt-4 text-sm sm:grid-cols-[130px_1fr]"><dt className="font-medium text-slate-500">Addresses findings</dt><dd className="break-all">{item.related_finding_ids.join(" · ")}</dd><dt className="font-medium text-slate-500">Expected effect</dt><dd>{item.expected_effect}</dd><dt className="font-medium text-slate-500">Effort estimate</dt><dd>{item.effort_estimate || "Not estimated"}</dd>{item.tradeoffs.length > 0 && <><dt className="font-medium text-slate-500">Trade-offs</dt><dd>{item.tradeoffs.join("; ")}</dd></>}{item.assumptions.length > 0 && <><dt className="font-medium text-slate-500">Assumptions</dt><dd>{item.assumptions.join("; ")}</dd></>}{item.evidence_refs.length > 0 && <><dt className="font-medium text-slate-500">Evidence IDs</dt><dd className="break-all">{item.evidence_refs.join(" · ")}</dd></>}</dl>
      {item.decision?.decision === "edited" && <p className="mt-3 rounded-lg bg-blue-50 p-3 text-sm text-blue-950">Edited revision text: {item.decision.edited_text}</p>}
      <label className="mt-4 block"><span className="mb-1.5 block text-sm font-medium">Edit suggestion</span><textarea value={edits[item.id] ?? item.decision?.edited_text ?? item.proposed_change} onChange={(event) => setEdits((current) => ({ ...current, [item.id]: event.target.value }))} maxLength={2000} className="min-h-20 w-full rounded-xl border border-slate-200 p-3 text-sm" /></label>
      <div className="mt-4 flex flex-wrap gap-2"><button type="button" disabled={busyId !== null} onClick={() => void decide(item, "accepted")} className={`${button} text-emerald-800`}><Check size={15} /> Accept</button><button type="button" disabled={busyId !== null} onClick={() => void decide(item, "rejected")} className={`${button} text-rose-800`}><X size={15} /> Reject</button><button type="button" disabled={busyId !== null || !(edits[item.id] ?? item.proposed_change).trim()} onClick={() => void decide(item, "edited")} className={button}><Pencil size={15} /> Save edited change</button></div>
    </Card>)}
    {batch?.improvements.length ? <Card className="flex flex-wrap items-center justify-between gap-3 p-5"><div><h3 className="font-semibold">Create a revision review</h3><p className="mt-1 text-sm text-slate-600">The draft will include the exact IDs of accepted and edited decisions only.</p></div><button type="button" disabled={busyId !== null || !batch.improvements.some((item) => item.decision && ["accepted", "edited"].includes(item.decision.decision))} onClick={() => void createRevision()} className={primary}>{busyId === "revision" ? <LoaderCircle className="animate-spin" size={16} /> : <Plus size={16} />}Review selected changes</button></Card> : null}
  </div>;
}
