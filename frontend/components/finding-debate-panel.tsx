"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { AlertCircle, LoaderCircle, MessageSquareText, RefreshCw, Send } from "lucide-react";
import { ApiRequestError, getFindingDebate, submitFindingDebate, type FindingDebateRecord, type FindingStatus } from "@/lib/api/client";
import { Card, Pill, button, primary } from "@/components/screen-states";

const statuses: FindingStatus[] = ["open", "discussed", "addressed", "dismissed", "unresolved"];

export function FindingDebatePanel({ findingId }: { findingId: string }) {
  const [record, setRecord] = useState<FindingDebateRecord | null>(null);
  const [intent, setIntent] = useState<"why" | "context">("context");
  const [content, setContent] = useState("");
  const [evidenceRefs, setEvidenceRefs] = useState<string[]>([]);
  const [proposedStatus, setProposedStatus] = useState<FindingStatus | "">("");
  const [rationale, setRationale] = useState("");
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const reload = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setRecord(await getFindingDebate(findingId));
    } catch (caught) {
      setError(caught instanceof ApiRequestError ? caught.message : "Finding discussion could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, [findingId]);

  useEffect(() => {
    let active = true;
    void getFindingDebate(findingId).then((loaded) => {
      if (active) setRecord(loaded);
    }).catch((caught) => {
      if (active) setError(caught instanceof ApiRequestError ? caught.message : "Finding discussion could not be loaded.");
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [findingId]);

  async function sendMessage(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!record || !content.trim()) return;
    setSending(true);
    setError(null);
    setNotice(null);
    try {
      const result = await submitFindingDebate(findingId, crypto.randomUUID(), {
        content: content.trim(),
        intent,
        evidence_refs: evidenceRefs,
        proposed_status: proposedStatus || null,
        rationale: rationale.trim() || null,
        expected_revision: proposedStatus ? record.finding.revision_number : null,
      });
      setRecord(result);
      setContent("");
      setRationale("");
      setEvidenceRefs([]);
      setProposedStatus("");
      setNotice("Discussion saved. The reply and any status change are limited to this finding.");
    } catch (caught) {
      const message = caught instanceof ApiRequestError ? caught.message : "Discussion could not be saved.";
      setError(message);
      if (caught instanceof ApiRequestError && caught.status === 409) setNotice("This finding changed in another session. Reload its latest status before trying again.");
    } finally {
      setSending(false);
    }
  }

  if (loading) return <Card className="p-6" role="status">Loading finding discussion…</Card>;
  if (!record) return <div className="space-y-4"><div role="alert" className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950">{error || "This finding could not be found. Run or open an analysis first."}</div><div className="flex flex-wrap gap-2"><button type="button" onClick={() => void reload()} className={button}><RefreshCw size={15} /> Reload</button><Link href="/" className={button}>Back to ideas</Link></div></div>;

  const statusUpdateReady = Boolean(proposedStatus && rationale.trim().length >= 20 && evidenceRefs.some((id) => record.available_evidence.some((item) => item.snapshot_id === id && item.support_status !== "candidate")));

  return (
    <div className="space-y-5">
      <Card className="p-5 sm:p-6">
        <div className="flex flex-wrap items-center gap-2"><Pill tone="blue">{record.finding.finding_type.replaceAll("_", " ")}</Pill><Pill>{record.finding.status}</Pill><Pill>Revision {record.finding.revision_number}</Pill></div>
        <h2 className="mt-3 text-xl font-semibold">{record.finding.title}</h2>
        <p className="mt-2 text-sm leading-6 text-slate-700">{record.finding.explanation}</p>
        {record.finding.why_it_matters && <p className="mt-3 text-sm leading-6 text-slate-600"><span className="font-medium">Why it matters:</span> {record.finding.why_it_matters}</p>}
        <p className="mt-3 text-xs text-slate-500">Discussion and status history apply only to this finding. Replies summarize saved information and do not expose private reasoning.</p>
      </Card>

      {error && <div role="alert" className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900"><AlertCircle size={17} className="mt-0.5 shrink-0" />{error}</div>}
      {notice && <div role="status" className="rounded-xl border border-blue-200 bg-blue-50 p-3 text-sm text-blue-900">{notice}</div>}

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_320px]">
        <Card className="min-w-0 p-5 sm:p-6">
          <h3 className="flex items-center gap-2 font-semibold"><MessageSquareText size={18} className="text-blue-700" /> Discussion</h3>
          {record.messages.length === 0 ? <p role="status" className="mt-4 rounded-lg bg-slate-50 p-4 text-sm text-slate-600">No discussion yet. Ask why this finding was raised or add context tied to it.</p> : <ol className="mt-4 space-y-3" aria-label="Finding discussion messages">
            {record.messages.map((message) => <li key={message.id} className={`max-w-[94%] rounded-2xl p-4 text-sm leading-6 ${message.speaker === "user" ? "ml-auto bg-blue-50 text-blue-950" : "bg-slate-100 text-slate-800"}`}><p className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">{message.speaker === "user" ? "User-provided" : "Saved-record summary"}</p><p className="whitespace-pre-wrap">{message.content}</p>{message.evidence_refs.length > 0 && <ul className="mt-2 space-y-1 border-t border-current/10 pt-2 text-xs">{message.evidence_refs.map((id) => { const evidence = record.available_evidence.find((item) => item.snapshot_id === id); return <li key={id}>{evidence ? <a href={evidence.url} target="_blank" rel="noopener noreferrer" className="underline">{evidence.title || evidence.url} · {evidence.support_status} · retrieved {new Date(evidence.retrieved_at).toLocaleDateString()}</a> : "Attached source"}</li>; })}</ul>}</li>)}
          </ol>}

          <form className="mt-5 space-y-4 border-t border-slate-100 pt-5" onSubmit={(event) => void sendMessage(event)}>
            <label className="block"><span className="mb-2 block text-sm font-medium">Discussion action</span><select value={intent} onChange={(event) => setIntent(event.target.value as "why" | "context")} className="w-full rounded-lg border border-slate-200 px-3 py-2.5 text-sm"><option value="context">Add context or ask a follow-up</option><option value="why">Ask why this finding was raised</option></select></label>
            <label className="block"><span className="mb-2 block text-sm font-medium">Your message</span><textarea value={content} onChange={(event) => setContent(event.target.value)} maxLength={4000} required className="min-h-24 w-full rounded-xl border border-slate-200 p-3 text-sm outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100" placeholder="Share information relevant to this finding…" /></label>

            {record.available_evidence.length > 0 && <fieldset><legend className="text-sm font-medium">Attach research already linked to this finding</legend><div className="mt-2 space-y-2">{record.available_evidence.map((evidence) => <label key={evidence.snapshot_id} className="flex items-start gap-2 rounded-lg border border-slate-200 p-3 text-sm"><input type="checkbox" checked={evidenceRefs.includes(evidence.snapshot_id)} onChange={(event) => setEvidenceRefs((current) => event.target.checked ? [...current, evidence.snapshot_id] : current.filter((id) => id !== evidence.snapshot_id))} className="mt-0.5 accent-blue-700" /><span className="min-w-0"><span className="block font-medium">{evidence.title || evidence.url}</span><span className="block text-xs text-slate-500">{evidence.support_status} · retrieved {new Date(evidence.retrieved_at).toLocaleDateString()}</span><span className="mt-1 block text-xs leading-5 text-slate-600">{evidence.excerpt}</span></span></label>)}</div></fieldset>}

            <details className="rounded-xl border border-slate-200 p-3"><summary className="cursor-pointer text-sm font-medium">Request a finding status update</summary><div className="mt-3 space-y-3"><label className="block"><span className="mb-1.5 block text-sm">New status</span><select value={proposedStatus} onChange={(event) => setProposedStatus(event.target.value as FindingStatus | "")} className="w-full rounded-lg border border-slate-200 px-3 py-2.5 text-sm"><option value="">Keep current status</option>{statuses.map((status) => <option key={status} value={status}>{status.replaceAll("_", " ")}</option>)}</select></label>{proposedStatus && <><label className="block"><span className="mb-1.5 block text-sm">Rationale (at least 20 characters)</span><textarea value={rationale} onChange={(event) => setRationale(event.target.value)} maxLength={2000} className="min-h-20 w-full rounded-lg border border-slate-200 p-3 text-sm" placeholder="Explain how the linked evidence changes this finding…" /></label><p className="text-xs text-slate-600">A status update needs research already assessed as supporting or contradicting this finding. The selected status is recorded as your decision.</p></>}</div></details>

            <div className="flex flex-wrap items-center justify-between gap-3"><button type="button" onClick={() => void reload()} className={button}><RefreshCw size={15} /> Reload latest</button><button type="submit" disabled={sending || !content.trim() || Boolean(proposedStatus && !statusUpdateReady)} className={primary}>{sending ? <LoaderCircle className="animate-spin" size={16} /> : <Send size={15} />}{sending ? "Saving discussion…" : proposedStatus ? "Save discussion and status" : "Save discussion"}</button></div>
          </form>
        </Card>

        <Card className="p-5">
          <h3 className="font-semibold">Finding history</h3>
          {record.history.length === 0 ? <p className="mt-3 text-sm text-slate-500">No status changes have been recorded.</p> : <ol className="mt-4 space-y-4">{record.history.map((item) => <li key={item.id} className="border-l-2 border-blue-200 pl-3"><p className="text-sm font-medium">{item.previous_status || "New"} → {item.new_status}</p><p className="mt-1 text-xs text-slate-500">User-provided decision · {new Date(item.created_at).toLocaleString()}</p>{item.rationale && <p className="mt-2 text-sm leading-5 text-slate-600">{item.rationale}</p>}{item.source_refs.length > 0 && <p className="mt-1 text-xs text-slate-500">{item.source_refs.length} cited source(s)</p>}</li>)}</ol>}
        </Card>
      </div>
    </div>
  );
}
