"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { AlertCircle, Check, LoaderCircle, ShieldCheck } from "lucide-react";
import { ApiRequestError, confirmRevisionDraft, getLatestRevisionDraft, type ConfirmedRevisionResult, type RevisionDraftRecord } from "@/lib/api/client";
import { Card, Pill, button, primary } from "@/components/screen-states";

export function RevisionReviewPanel({ ideaId }: { ideaId: string }) {
  const [draft, setDraft] = useState<RevisionDraftRecord | null>(null);
  const [confirmation, setConfirmation] = useState<ConfirmedRevisionResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const loaded = await getLatestRevisionDraft(ideaId);
      setDraft(loaded);
      if (loaded.status === "confirmed" && loaded.confirmed_version_id) {
        setConfirmation({ draft: loaded, confirmed_version_id: loaded.confirmed_version_id, version_number: loaded.base_version_number + 1, confirmed_at: "" });
      }
    } catch (caught) {
      if (caught instanceof ApiRequestError && caught.status === 404) setDraft(null);
      else setError(caught instanceof ApiRequestError ? caught.message : "Revision draft could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, [ideaId]);

  useEffect(() => {
    let active = true;
    void getLatestRevisionDraft(ideaId).then((loaded) => {
      if (!active) return;
      setDraft(loaded);
      if (loaded.status === "confirmed" && loaded.confirmed_version_id) {
        setConfirmation({ draft: loaded, confirmed_version_id: loaded.confirmed_version_id, version_number: loaded.base_version_number + 1, confirmed_at: "" });
      }
    }).catch((caught: unknown) => {
      if (!active || (caught instanceof ApiRequestError && caught.status === 404)) return;
      setError(caught instanceof ApiRequestError ? caught.message : "Revision draft could not be loaded.");
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [ideaId]);

  async function confirm() {
    if (!draft) return;
    setSaving(true);
    setError(null);
    try {
      const saved = await confirmRevisionDraft(draft.id, crypto.randomUUID());
      setConfirmation(saved);
      setDraft(saved.draft);
    } catch (caught) {
      setError(caught instanceof ApiRequestError ? caught.message : "The confirmed version could not be saved.");
    } finally {
      setSaving(false);
    }
  }

  if (loading) return <Card className="p-6" role="status">Loading revision review…</Card>;
  if (!draft) return <div className="space-y-4"><Card role={error ? "alert" : "status"} className="p-5 text-sm text-slate-600">{error || "No revision review is saved yet. Accept or edit suggestions to create one."}</Card><Link href={`/ideas/${encodeURIComponent(ideaId)}/improvements`} className={button}>Review improvements</Link></div>;

  const before = draft.before;
  const after = draft.after;
  const beforeContext = before.context as Record<string, { value?: string | null; amount?: number | null; currency?: string | null; certainty?: string }> | undefined;
  const afterContext = after.context as Record<string, { value?: string | null; amount?: number | null; currency?: string | null; certainty?: string }> | undefined;
  return <div className="space-y-5">
    {error && <div role="alert" className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900"><AlertCircle size={17} className="mt-0.5 shrink-0" />{error}<button type="button" onClick={() => void reload()} className="ml-auto underline">Reload</button></div>}
    {confirmation ? <Card role="status" className="border-emerald-200 bg-emerald-50 p-5"><h2 className="flex items-center gap-2 font-semibold text-emerald-950"><ShieldCheck size={18} /> Confirmed version saved</h2><p className="mt-2 text-sm text-emerald-900">Version {confirmation.version_number} was saved. The original version remains unchanged.</p><Link href={`/ideas/${encodeURIComponent(ideaId)}/compare`} className={`${button} mt-3`}>Compare versions</Link></Card> : <Card className="border-amber-200 bg-amber-50 p-5"><h2 className="font-semibold text-amber-950">Draft review · not yet confirmed</h2><p className="mt-2 text-sm leading-6 text-amber-900">Only the listed accepted and edited suggestions are included. Confirming saves a new immutable version. Review both snapshots and every selected decision before you continue.</p></Card>}

    <div className="grid gap-4 lg:grid-cols-2">
      <Card className="p-5"><Pill>Before · current draft</Pill><h3 className="mt-3 font-semibold">{String(before.title ?? "Untitled idea")}</h3><p className="mt-2 whitespace-pre-wrap text-sm leading-6 text-slate-600">{String(before.description ?? "")}</p><p className="mt-4 text-xs font-semibold uppercase tracking-wide text-slate-400">Known context</p><ul className="mt-2 space-y-1 text-sm text-slate-600">{Object.entries(beforeContext ?? {}).map(([key, field]) => <li key={key}><span className="capitalize">{key.replaceAll("_", " ")}</span>: {field.certainty === "known" ? field.value ?? `${field.amount ?? ""} ${field.currency ?? ""}` : field.certainty ?? "unset"}</li>)}</ul></Card>
      <Card className="border-blue-200 p-5"><Pill tone="blue">After · proposed draft</Pill><h3 className="mt-3 font-semibold">{String(after.title ?? "Untitled idea")}</h3><p className="mt-2 whitespace-pre-wrap text-sm leading-6 text-slate-700">{String(after.description ?? "")}</p><p className="mt-4 text-xs font-semibold uppercase tracking-wide text-slate-400">Known context</p><ul className="mt-2 space-y-1 text-sm text-slate-600">{Object.entries(afterContext ?? {}).map(([key, field]) => <li key={key}><span className="capitalize">{key.replaceAll("_", " ")}</span>: {field.certainty === "known" ? field.value ?? `${field.amount ?? ""} ${field.currency ?? ""}` : field.certainty ?? "unset"}</li>)}</ul></Card>
    </div>

    <Card className="p-5 sm:p-6"><div className="flex flex-wrap items-start justify-between gap-3"><div><h3 className="font-semibold">Exact selected changes</h3><p className="mt-1 text-sm text-slate-500">Base version {draft.base_version_number} · {draft.selected_decision_ids.length} selected decision IDs</p></div><Link href={`/ideas/${encodeURIComponent(ideaId)}/improvements`} className={button}>Back to decisions</Link></div><ol className="mt-4 space-y-3">{draft.changes.map((change) => <li key={change.decision_id} className="rounded-xl border border-slate-200 p-4"><div className="flex flex-wrap items-center gap-2"><Pill tone={change.decision === "edited" ? "blue" : "green"}>{change.decision}</Pill><span className="font-semibold">{change.title}</span></div><p className="mt-2 text-sm leading-6 text-slate-700">{change.proposed_change}</p><p className="mt-2 text-sm text-slate-600">Expected effect: {change.expected_effect}</p><p className="mt-2 break-all text-xs text-slate-500">Decision {change.decision_id} · improvement {change.improvement_id} · findings {change.finding_ids.join(", ")}</p>{change.evidence_refs.length > 0 && <p className="mt-1 break-all text-xs text-slate-500">Evidence IDs: {change.evidence_refs.join(", ")}</p>}</li>)}</ol>
      {!confirmation && <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-5"><p className="max-w-xl text-xs leading-5 text-slate-500">This action creates a new confirmed version and records the exact selected changes. Your original snapshot and current editable draft are preserved.</p><button type="button" disabled={saving} onClick={() => void confirm()} className={primary}>{saving ? <LoaderCircle className="animate-spin" size={16} /> : <Check size={16} />}{saving ? "Saving confirmed version…" : "Confirm and save version"}</button></div>}
    </Card>
  </div>;
}
