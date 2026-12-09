"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { AlertCircle, Check, LoaderCircle, Plus, Save, Search } from "lucide-react";
import {
  ApiRequestError,
  getDifferentiation,
  saveDifferentiation,
  type ComparisonEntryInput,
  type ComparisonOptionRecord,
  type ComparisonStatus,
  type DifferentiationRecord,
} from "@/lib/api/client";
import { Card, Pill, button, primary } from "@/components/screen-states";

const IDEA_KEY = "__idea__";
const statuses: { value: ComparisonStatus; label: string }[] = [
  { value: "not_checked", label: "Not checked" },
  { value: "unknown", label: "Unknown" },
  { value: "present", label: "Present" },
  { value: "absent", label: "Absent" },
];

type CellDraft = { status: ComparisonStatus; value: string; evidenceSnapshotId: string | null };
type FeatureDraft = { key: string; cells: Record<string, CellDraft> };

function blankCell(): CellDraft {
  return { status: "not_checked", value: "", evidenceSnapshotId: null };
}

function fromRecord(record: DifferentiationRecord): FeatureDraft[] {
  return record.features.map((feature) => ({
    key: feature.key,
    cells: Object.fromEntries(feature.cells.map((cell) => [
      cell.source_id ?? IDEA_KEY,
      {
        status: cell.status,
        value: cell.value ?? "",
        evidenceSnapshotId: cell.evidence?.snapshot_id ?? null,
      },
    ])),
  }));
}

export function DifferentiationPanel({ ideaId }: { ideaId: string }) {
  const [record, setRecord] = useState<DifferentiationRecord | null>(null);
  const [selectedSources, setSelectedSources] = useState<string[]>([]);
  const [features, setFeatures] = useState<FeatureDraft[]>([]);
  const [newFeature, setNewFeature] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    void getDifferentiation(ideaId).then((loaded) => {
      if (!active) return;
      setRecord(loaded);
      const savedFeatures = fromRecord(loaded);
      setFeatures(savedFeatures);
      const savedSources = savedFeatures[0]
        ? Object.keys(savedFeatures[0].cells).filter((key) => key !== IDEA_KEY)
        : loaded.candidates.map((candidate) => candidate.source_id).filter((id): id is string => Boolean(id));
      setSelectedSources(savedSources);
    }).catch((caught: unknown) => {
      if (active) setError(caught instanceof ApiRequestError ? caught.message : "Comparison could not be loaded.");
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [ideaId]);

  const candidates = useMemo(() => record?.candidates ?? [], [record]);
  const sourceById = useMemo(
    () => new Map(candidates.filter((item) => item.source_id).map((item) => [item.source_id as string, item])),
    [candidates],
  );

  function addFeature() {
    const key = newFeature.trim();
    if (!key || features.some((feature) => feature.key.toLowerCase() === key.toLowerCase())) return;
    setFeatures((current) => [...current, { key, cells: { [IDEA_KEY]: blankCell() } }]);
    setNewFeature("");
    setSaved(false);
  }

  function toggleSource(sourceId: string, checked: boolean) {
    setSelectedSources((current) => checked ? [...current, sourceId] : current.filter((id) => id !== sourceId));
    setFeatures((current) => current.map((feature) => {
      const cells = { ...feature.cells };
      if (checked) cells[sourceId] = blankCell();
      else delete cells[sourceId];
      return { ...feature, cells };
    }));
    setSaved(false);
  }

  function updateCell(featureIndex: number, subjectKey: string, patch: Partial<CellDraft>) {
    setFeatures((current) => current.map((feature, index) => index === featureIndex
      ? { ...feature, cells: { ...feature.cells, [subjectKey]: { ...blankCell(), ...feature.cells[subjectKey], ...patch } } }
      : feature));
    setSaved(false);
  }

  async function save() {
    if (!record) return;
    setSaving(true);
    setSaved(false);
    setError(null);
    const subjects = [IDEA_KEY, ...selectedSources];
    const payload = features.map((feature) => ({
      key: feature.key,
      entries: subjects.map((subjectKey): ComparisonEntryInput => {
        const cell = feature.cells[subjectKey] ?? blankCell();
        return {
          source_id: subjectKey === IDEA_KEY ? null : subjectKey,
          status: cell.status,
          value: cell.value.trim() || null,
          evidence_snapshot_id: subjectKey === IDEA_KEY ? null : cell.evidenceSnapshotId,
        };
      }),
    }));
    try {
      const result = await saveDifferentiation(ideaId, payload);
      setRecord(result);
      setFeatures(fromRecord(result));
      setSaved(true);
    } catch (caught) {
      setError(caught instanceof ApiRequestError ? caught.message : "Comparison could not be saved.");
    } finally {
      setSaving(false);
    }
  }

  if (loading) return <Card className="p-6" role="status">Loading saved comparison…</Card>;
  if (!record) return <div className="space-y-4"><div role="alert" className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950">{error || "Run research before comparing alternatives."}</div><Link href={`/ideas/${encodeURIComponent(ideaId)}/research`} className={primary}><Search size={16} /> Open research</Link></div>;

  return (
    <div className="space-y-5">
      <Card className="p-5 sm:p-7">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-3xl">
            <Pill tone="blue">Evidence-linked comparison</Pill>
            <h2 className="mt-3 text-xl font-semibold">Compare features side by side</h2>
            <p className="mt-2 text-sm leading-6 text-slate-600">Add the features you want to compare. Values stay “not checked” until you review them. Mark a candidate present or absent only after choosing its saved source excerpt.</p>
          </div>
          <Link href={`/ideas/${encodeURIComponent(ideaId)}/research`} className={button}><Search size={15} /> Review sources</Link>
        </div>
        {candidates.length === 0 ? <p className="mt-5 rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm text-slate-600">This search has no source candidates. You can still list idea features; alternatives will remain unavailable until a later search finds sources.</p> : (
          <fieldset className="mt-5">
            <legend className="text-sm font-semibold">Alternatives in this comparison</legend>
            <div className="mt-3 flex flex-wrap gap-2">
              {candidates.map((candidate) => candidate.source_id && (
                <label key={candidate.source_id} className="flex max-w-full cursor-pointer items-start gap-2 rounded-xl border border-slate-200 px-3 py-2.5 text-sm hover:bg-slate-50 focus-within:ring-2 focus-within:ring-blue-200">
                  <input type="checkbox" checked={selectedSources.includes(candidate.source_id)} onChange={(event) => toggleSource(candidate.source_id!, event.target.checked)} className="mt-0.5 accent-blue-700" />
                  <span className="min-w-0"><span className="block font-medium">{candidate.label}</span><span className="block truncate text-xs text-slate-500">{candidate.url}</span><span className="mt-1 block text-[11px] text-slate-500">Retrieved {candidate.retrieved_at ? new Date(candidate.retrieved_at).toLocaleDateString() : "date unknown"} · {candidate.extraction_status ?? "extraction unknown"} · {candidate.freshness_status ?? "freshness unknown"}</span></span>
                </label>
              ))}
            </div>
          </fieldset>
        )}
        <div className="mt-5 flex flex-col gap-2 sm:flex-row">
          <label className="min-w-0 flex-1"><span className="sr-only">Feature to compare</span><input value={newFeature} maxLength={160} onChange={(event) => setNewFeature(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter") { event.preventDefault(); addFeature(); } }} className="w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100" placeholder="Add a feature, e.g. weekend availability" /></label>
          <button type="button" onClick={addFeature} disabled={!newFeature.trim()} className={button}><Plus size={15} /> Add feature</button>
        </div>
      </Card>

      {error && <div role="alert" className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900"><AlertCircle size={17} className="mt-0.5 shrink-0" />{error}</div>}
      {saved && <div role="status" className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-900"><Check size={16} /> Comparison saved with its source references.</div>}

      {features.length === 0 ? (
        <Card className="p-6 text-sm text-slate-600" role="status">No comparison features yet. Add a feature above to start a user-reviewed matrix.</Card>
      ) : (
        <Card className="min-w-0 max-w-full overflow-hidden">
          <div className="hidden w-full min-w-0 max-w-full overflow-x-auto md:block">
            <table className="w-full min-w-[720px] border-collapse text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase text-slate-500"><tr>
                <th scope="col" className="bg-slate-50 px-4 py-3">Feature</th>
                <th scope="col" className="min-w-64 px-4 py-3">{record.idea_label} · your information</th>
                {selectedSources.map((id) => <th scope="col" key={id} className="min-w-72 px-4 py-3">{sourceById.get(id)?.label ?? "Alternative"}</th>)}
              </tr></thead>
              <tbody className="divide-y divide-slate-100">
                {features.map((feature, featureIndex) => <tr key={feature.key} className="align-top">
                  <th scope="row" className="px-4 py-4 text-sm font-semibold">{feature.key}</th>
                  {[IDEA_KEY, ...selectedSources].map((subjectKey) => {
                    const cell = feature.cells[subjectKey] ?? blankCell();
                    const candidate: ComparisonOptionRecord | undefined = subjectKey === IDEA_KEY ? undefined : sourceById.get(subjectKey);
                    const requiresEvidence = subjectKey !== IDEA_KEY && ["present", "absent"].includes(cell.status);
                    return <td key={subjectKey} className="px-4 py-4">
                      <label className="block"><span className="sr-only">{feature.key} status for {subjectKey === IDEA_KEY ? record.idea_label : candidate?.label ?? "alternative"}</span><select value={cell.status} onChange={(event) => {
                        const status = event.target.value as ComparisonStatus;
                        updateCell(featureIndex, subjectKey, {
                          status,
                          evidenceSnapshotId: subjectKey !== IDEA_KEY && ["present", "absent"].includes(status) ? candidate?.snapshot_id ?? null : null,
                        });
                      }} className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-100">{statuses.map((status) => <option key={status.value} value={status.value}>{status.label}</option>)}</select></label>
                      {subjectKey === IDEA_KEY && ["present", "absent"].includes(cell.status) && <label className="mt-2 block"><span className="sr-only">User-provided value for {feature.key}</span><input value={cell.value} onChange={(event) => updateCell(featureIndex, subjectKey, { value: event.target.value })} className="w-full rounded-lg border border-slate-200 px-2.5 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-100" placeholder="Describe what you know" /></label>}
                      {requiresEvidence && candidate?.snapshot_id && <details className="mt-2 rounded-lg bg-blue-50 p-2.5 text-xs text-blue-950"><summary className="cursor-pointer font-medium">Source excerpt · {candidate.freshness_status ?? "freshness unknown"} · {candidate.extraction_status ?? "extraction unknown"}</summary><p className="mt-2 whitespace-pre-wrap leading-5">{candidate.excerpt}</p><a href={candidate.url ?? "#"} target="_blank" rel="noopener noreferrer" className="mt-2 inline-block font-medium underline">Open source</a></details>}
                      {requiresEvidence && !candidate?.snapshot_id && <p className="mt-2 text-xs text-rose-700">No source excerpt is available for this cell.</p>}
                      {subjectKey !== IDEA_KEY && cell.status === "not_checked" && <p className="mt-2 text-xs text-slate-500">Not checked against the available source.</p>}
                      {subjectKey !== IDEA_KEY && cell.status === "unknown" && <p className="mt-2 text-xs text-slate-500">Current evidence does not establish this feature.</p>}
                    </td>;
                  })}
                </tr>)}
              </tbody>
            </table>
          </div>
          <div className="space-y-3 p-4 md:hidden">
            {features.map((feature, featureIndex) => <section key={feature.key} className="rounded-xl border border-slate-200 p-3">
              <h3 className="font-semibold">{feature.key}</h3>
              {[IDEA_KEY, ...selectedSources].map((subjectKey) => {
                const cell = feature.cells[subjectKey] ?? blankCell();
                const candidate: ComparisonOptionRecord | undefined = subjectKey === IDEA_KEY ? undefined : sourceById.get(subjectKey);
                const requiresEvidence = subjectKey !== IDEA_KEY && ["present", "absent"].includes(cell.status);
                const subjectLabel = subjectKey === IDEA_KEY ? `${record.idea_label} · your information` : candidate?.label ?? "Alternative";
                return <div key={subjectKey} className="mt-3 min-w-0 border-t border-slate-100 pt-3">
                  <p className="mb-2 text-xs font-semibold text-slate-600">{subjectLabel}</p>
                  <label className="block"><span className="sr-only">{feature.key} status for {subjectKey === IDEA_KEY ? record.idea_label : candidate?.label ?? "alternative"}</span><select value={cell.status} onChange={(event) => {
                    const status = event.target.value as ComparisonStatus;
                    updateCell(featureIndex, subjectKey, {
                      status,
                      evidenceSnapshotId: subjectKey !== IDEA_KEY && ["present", "absent"].includes(status) ? candidate?.snapshot_id ?? null : null,
                    });
                  }} className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-100">{statuses.map((status) => <option key={status.value} value={status.value}>{status.label}</option>)}</select></label>
                  {subjectKey === IDEA_KEY && ["present", "absent"].includes(cell.status) && <label className="mt-2 block"><span className="sr-only">User-provided value for {feature.key}</span><input value={cell.value} onChange={(event) => updateCell(featureIndex, subjectKey, { value: event.target.value })} className="w-full rounded-lg border border-slate-200 px-2.5 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-100" placeholder="Describe what you know" /></label>}
                  {requiresEvidence && candidate?.snapshot_id && <details className="mt-2 rounded-lg bg-blue-50 p-2.5 text-xs text-blue-950"><summary className="cursor-pointer font-medium">Source excerpt · {candidate.freshness_status ?? "freshness unknown"} · {candidate.extraction_status ?? "extraction unknown"}</summary><p className="mt-2 whitespace-pre-wrap leading-5">{candidate.excerpt}</p><a href={candidate.url ?? "#"} target="_blank" rel="noopener noreferrer" className="mt-2 inline-block font-medium underline">Open source</a></details>}
                  {requiresEvidence && !candidate?.snapshot_id && <p className="mt-2 text-xs text-rose-700">No source excerpt is available for this cell.</p>}
                  {subjectKey !== IDEA_KEY && cell.status === "not_checked" && <p className="mt-2 text-xs text-slate-500">Not checked against the available source.</p>}
                  {subjectKey !== IDEA_KEY && cell.status === "unknown" && <p className="mt-2 text-xs text-slate-500">Current evidence does not establish this feature.</p>}
                </div>;
              })}
            </section>)}
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 px-4 py-4">
            <p className="text-xs text-slate-500">“Unknown” means evidence did not establish a value. “Not checked” means no assessment was made.</p>
            <button type="button" disabled={saving} onClick={() => void save()} className={primary}>{saving ? <LoaderCircle className="animate-spin" size={16} /> : <Save size={16} />}{saving ? "Saving comparison…" : "Save comparison"}</button>
          </div>
        </Card>
      )}
    </div>
  );
}
