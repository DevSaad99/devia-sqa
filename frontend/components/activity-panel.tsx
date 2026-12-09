"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Activity, AlertCircle, LoaderCircle, Pause, Play, RefreshCw, Search } from "lucide-react";
import { ApiRequestError, cancelEvaluation, getEvaluationEvents, getEvaluationStatus, getEvaluationUsage, resumeEvaluation, type EvaluationEventRecord, type EvaluationStatusRecord, type EvaluationUsageRecord } from "@/lib/api/client";
import { Card, Pill, button, primary } from "@/components/screen-states";

function label(value: string): string {
  return value.replaceAll("_", " ").replaceAll(".", " · ");
}

function time(value: string): string {
  return new Date(value).toLocaleString();
}

export function ActivityPanel({ evaluationId }: { evaluationId: string }) {
  const router = useRouter();
  const [status, setStatus] = useState<EvaluationStatusRecord | null>(null);
  const [usage, setUsage] = useState<EvaluationUsageRecord | null>(null);
  const [events, setEvents] = useState<EvaluationEventRecord[]>([]);
  const [initialLoading, setInitialLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionBusy, setActionBusy] = useState(false);

  useEffect(() => {
    let active = true;
    let cursor = 0;
    const poll = async () => {
      if (active) setRefreshing(true);
      try {
        const [savedStatus, savedUsage, page] = await Promise.all([
          getEvaluationStatus(evaluationId),
          getEvaluationUsage(evaluationId),
          getEvaluationEvents(evaluationId, cursor),
        ]);
        if (!active) return;
        setStatus(savedStatus);
        setUsage(savedUsage);
        if (page.events.length > 0) {
          cursor = page.next_after;
          setEvents((current) => {
            const known = new Set(current.map((event) => event.sequence_number));
            return [...current, ...page.events.filter((event) => !known.has(event.sequence_number))];
          });
        }
        setError(null);
      } catch (caught) {
        if (active) setError(caught instanceof ApiRequestError ? caught.message : "Activity could not be loaded.");
      } finally {
        if (active) {
          setInitialLoading(false);
          setRefreshing(false);
        }
      }
    };
    void poll();
    const timer = window.setInterval(() => void poll(), 3000);
    return () => { active = false; window.clearInterval(timer); };
  }, [evaluationId]);

  async function act(action: "resume" | "cancel") {
    setActionBusy(true);
    setActionError(null);
    try {
      const result = action === "resume"
        ? await resumeEvaluation(evaluationId)
        : await cancelEvaluation(evaluationId);
      if (result.pause_stage === "revision_confirmation" && result.idea_id) {
        router.push(`/ideas/${encodeURIComponent(result.idea_id)}/revision-review`);
      }
      const [savedStatus, savedUsage] = await Promise.all([getEvaluationStatus(evaluationId), getEvaluationUsage(evaluationId)]);
      setStatus(savedStatus);
      setUsage(savedUsage);
    } catch (caught) {
      setActionError(caught instanceof ApiRequestError ? caught.message : "The workflow action could not be completed.");
    } finally {
      setActionBusy(false);
    }
  }

  if (initialLoading) return <Card className="p-6" role="status">Loading saved activity…</Card>;
  if (error && !status) return <Card role="alert" className="flex flex-wrap items-center justify-between gap-3 border-rose-200 bg-rose-50 p-5 text-sm text-rose-900"><span className="flex items-start gap-2"><AlertCircle size={17} className="mt-0.5 shrink-0" />{error}</span><button className={button} onClick={() => window.location.reload()} type="button"><RefreshCw size={14} /> Retry</button></Card>;
  if (!status || !usage) return <Card role="status" className="p-5">Activity is not available yet.</Card>;

  const pauseStage = typeof status.budget.pause_stage === "string" ? status.budget.pause_stage : null;

  return <div className="space-y-5">
    {(error || actionError) && <Card role="alert" className="flex flex-wrap items-center gap-2 border-amber-200 bg-amber-50 p-4 text-sm text-amber-950"><AlertCircle size={16} />{actionError ?? error}</Card>}
    <Card className="flex flex-wrap items-start justify-between gap-4 p-5"><div><div className="flex flex-wrap items-center gap-2"><h2 className="flex items-center gap-2 font-semibold"><Activity size={18} className="text-blue-700" /> Evaluation activity</h2><Pill tone={status.status === "completed" || status.status === "incomplete" ? "green" : status.status.includes("waiting") ? "amber" : "blue"}>{label(status.status)}</Pill></div><p className="mt-2 text-sm text-slate-600">{status.current_node ? `Current step: ${label(status.current_node)}.` : "No workflow node is currently running."} Updates refresh from persisted records every three seconds.</p><p className="mt-1 break-all text-xs text-slate-400">Evaluation {status.evaluation_id}</p>{pauseStage === "human_review" && <div className="mt-4 flex flex-wrap gap-2"><Link className={button} href={`/ideas/${encodeURIComponent(status.idea_id)}/research`}>Review research</Link><Link className={button} href={`/ideas/${encodeURIComponent(status.idea_id)}/differentiation`}>Review comparison</Link><Link className={button} href={`/ideas/${encodeURIComponent(status.idea_id)}/overview`}>Review findings</Link><Link className={button} href={`/ideas/${encodeURIComponent(status.idea_id)}/improvements`}>Review improvements</Link></div>}{status.status === "waiting_for_clarification" && <Link className={`${button} mt-4`} href={`/ideas/${encodeURIComponent(status.idea_id)}/clarification?evaluationId=${encodeURIComponent(evaluationId)}`}>Answer clarification questions</Link>}{status.status === "waiting_for_provider" && <Link className={`${button} mt-4`} href="/settings/models">Review model settings</Link>}</div>{status.status === "waiting_for_user" && <div className="flex flex-wrap gap-2"><button type="button" disabled={actionBusy} onClick={() => void act("resume")} className={primary}>{actionBusy ? <LoaderCircle size={15} className="animate-spin" /> : <Play size={15} />} Continue workflow</button><button type="button" disabled={actionBusy} onClick={() => void act("cancel")} className={button}><Pause size={15} /> Cancel</button></div>}</Card>
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">{[
      ["Model dispatches", String(usage.dispatch_count)], ["Search calls", String(usage.search_calls)], ["Extraction calls", String(usage.extraction_calls)],
      ["Token usage", usage.input_tokens === null && usage.output_tokens === null ? "Not reported" : `${usage.input_tokens ?? "?"} in · ${usage.output_tokens ?? "?"} out${usage.token_total_is_partial ? " · partial" : ""}`],
    ].map(([title, value]) => <Card key={title} className="p-4"><p className="text-xs font-medium text-slate-500">{title}</p><p className="mt-2 break-words text-lg font-semibold">{value}</p></Card>)}</div>
    <Card className="p-5"><div className="flex items-center justify-between gap-3"><div><h3 className="font-semibold">Persisted progress events</h3><p className="mt-1 text-xs text-slate-500">Reconnecting reads events after the last saved sequence; it does not start another evaluation.</p></div>{refreshing && <LoaderCircle size={16} className="animate-spin text-slate-400" aria-label="Refreshing activity" />}</div>{events.length === 0 ? <p className="mt-5 text-sm text-slate-500">No progress events have been recorded yet.</p> : <ol className="mt-5 space-y-4">{events.map((event) => <li key={event.id} className="flex gap-3 border-l-2 border-blue-100 pl-4"><span className="mt-1 size-2 shrink-0 rounded-full bg-blue-600" /><div className="min-w-0 flex-1"><div className="flex flex-wrap items-center justify-between gap-2"><p className="font-medium">{label(event.event_type)}</p><time className="text-xs text-slate-400">{time(event.created_at)}</time></div><p className="mt-1 text-xs text-slate-500">Event {event.sequence_number}{Object.keys(event.summary).length ? ` · ${Object.entries(event.summary).map(([key, value]) => `${label(key)}: ${Array.isArray(value) ? value.join("; ") : String(value)}`).join(" · ")}` : ""}</p></div></li>)}</ol>}</Card>
    <div className="grid gap-5 xl:grid-cols-2"><Card className="p-5"><h3 className="font-semibold">Model attempts</h3>{usage.model_calls.length === 0 ? <p className="mt-4 text-sm text-slate-500">No model dispatch records are linked to this evaluation.</p> : <ol className="mt-4 space-y-3">{usage.model_calls.map((call, index) => { const previous = usage.model_calls[index - 1]; const switched = previous !== undefined && previous.provider !== call.provider; return <li key={call.id} className="rounded-xl border border-slate-100 p-4"><div className="flex flex-wrap items-center justify-between gap-2"><p className="font-medium">{call.provider} · {call.model}</p><Pill tone={call.outcome === "succeeded" ? "green" : "amber"}>{call.outcome}</Pill></div><p className="mt-1 text-xs text-slate-500">{call.account_group ? `Account ${call.account_group} · ` : ""}Attempt {call.attempt_number ?? "—"}{switched ? " · provider switched" : ""}{call.latency_ms !== null ? ` · ${call.latency_ms} ms` : ""}{call.error_kind ? ` · ${label(call.error_kind)}` : ""}</p>{Object.keys(call.usage).length > 0 && <p className="mt-2 text-xs text-slate-600">{call.usage.input_tokens ?? "?"} input tokens · {call.usage.output_tokens ?? "?"} output tokens</p>}</li>; })}</ol>}</Card><Card className="p-5"><h3 className="flex items-center gap-2 font-semibold"><Search size={16} className="text-blue-700" /> Public research tool calls</h3>{usage.tool_calls.length === 0 ? <p className="mt-4 text-sm text-slate-500">No search or extraction calls are linked to this evaluation.</p> : <ol className="mt-4 space-y-3">{usage.tool_calls.map((call) => <li key={call.id} className="rounded-xl border border-slate-100 p-4"><div className="flex flex-wrap items-center justify-between gap-2"><p className="font-medium">{label(call.tool_name)}</p><Pill tone={call.outcome === "succeeded" || call.outcome === "completed" ? "green" : "amber"}>{call.outcome}</Pill></div><p className="mt-1 text-xs text-slate-500">{time(call.created_at)}{call.latency_ms !== null ? ` · ${call.latency_ms} ms` : ""}</p><p className="mt-2 break-words text-xs text-slate-500">Limits and counts: {Object.entries(call.limits).map(([key, value]) => `${label(key)} ${String(value)}`).join(" · ") || "not reported"}</p></li>)}</ol>}</Card></div>
  </div>;
}
