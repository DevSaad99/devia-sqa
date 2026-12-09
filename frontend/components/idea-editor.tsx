"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, BookmarkCheck, CircleAlert, LoaderCircle } from "lucide-react";
import { Card, button, primary } from "@/components/screen-states";
import {
  ApiRequestError,
  createIdea,
  getIdea,
  updateIdea,
  type BudgetContextField,
  type IdeaContext,
  type IdeaPayload,
  type IdeaRecord,
  type TextContextField,
} from "@/lib/api/client";

const emptyText = (): TextContextField => ({ value: null, certainty: "unset" });
const emptyBudget = (): BudgetContextField => ({ amount: null, currency: null, certainty: "unset" });
const emptyContext = (): IdeaContext => ({
  customer: emptyText(),
  region: emptyText(),
  budget: emptyBudget(),
  goal: emptyText(),
  stage: emptyText(),
  skills_resources: emptyText(),
  constraints: emptyText(),
});

const emptyPayload = (): IdeaPayload => ({
  title: "",
  description: "",
  idea_type: null,
  context: emptyContext(),
});

function TextContextInput({
  label,
  field,
  onChange,
}: {
  label: string;
  field: TextContextField;
  onChange: (field: TextContextField) => void;
}) {
  const notSure = field.certainty === "not_sure";
  return (
    <div>
      <label className="block text-sm font-medium text-slate-800">{label}
        <input
          className="mt-2 w-full rounded-xl border border-slate-200 px-3.5 py-3 text-sm outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-50 disabled:text-slate-400"
          value={field.value ?? ""}
          disabled={notSure}
          onChange={(event) => {
            const value = event.currentTarget.value;
            onChange({ value: value || null, certainty: value ? "known" : "unset" });
          }}
        />
      </label>
      <label className="mt-2 inline-flex items-center gap-2 text-xs text-slate-600">
        <input
          type="checkbox"
          checked={notSure}
          onChange={(event) => onChange(event.currentTarget.checked ? { value: null, certainty: "not_sure" } : emptyText())}
        />
        I’m not sure yet
      </label>
    </div>
  );
}

function BudgetInput({
  field,
  onChange,
}: {
  field: BudgetContextField;
  onChange: (field: BudgetContextField) => void;
}) {
  const notSure = field.certainty === "not_sure";
  const known = field.certainty === "known";
  return (
    <div>
      <span className="block text-sm font-medium text-slate-800">Available budget</span>
      <div className="mt-2 grid grid-cols-[minmax(0,1fr)_100px] gap-2">
        <input
          aria-label="Budget amount"
          type="number"
          min="0"
          step="0.01"
          className="w-full rounded-xl border border-slate-200 px-3.5 py-3 text-sm outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-50 disabled:text-slate-400"
          value={field.amount ?? ""}
          disabled={notSure}
          onChange={(event) => {
            const amount = event.currentTarget.value ? Number(event.currentTarget.value) : null;
            const certainty = amount !== null || field.currency ? "known" : "unset";
            onChange({ amount, currency: field.currency, certainty });
          }}
        />
        <input
          aria-label="Budget currency"
          maxLength={3}
          className="w-full rounded-xl border border-slate-200 px-3.5 py-3 text-sm uppercase outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-50 disabled:text-slate-400"
          value={field.currency ?? ""}
          disabled={notSure}
          onChange={(event) => {
            const currency = event.currentTarget.value.toUpperCase() || null;
            const certainty = field.amount !== null || currency !== null ? "known" : "unset";
            onChange({ amount: field.amount, currency, certainty });
          }}
        />
      </div>
      <label className="mt-2 inline-flex items-center gap-2 text-xs text-slate-600">
        <input
          type="checkbox"
          checked={notSure}
          onChange={(event) => onChange(event.currentTarget.checked ? { amount: null, currency: null, certainty: "not_sure" } : emptyBudget())}
        />
        I’m not sure yet
      </label>
      {!known && !notSure && <p className="mt-1 text-xs text-slate-400">Leave blank if you have not estimated it.</p>}
    </div>
  );
}

function payloadFromIdea(idea: IdeaRecord): IdeaPayload {
  return {
    title: idea.title,
    description: idea.description,
    idea_type: idea.idea_type,
    context: idea.context,
  };
}

export function IdeaEditor({ ideaId }: { ideaId?: string }) {
  const router = useRouter();
  const [payload, setPayload] = useState<IdeaPayload>(emptyPayload);
  const [savedIdea, setSavedIdea] = useState<IdeaRecord | null>(null);
  const [loading, setLoading] = useState(Boolean(ideaId));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedMessage, setSavedMessage] = useState<string | null>(null);
  const createKey = useRef<string | null>(null);
  const updateKey = useRef<string | null>(null);

  useEffect(() => {
    if (!ideaId) return;
    let active = true;
    void getIdea(ideaId).then((idea) => {
      if (!active) return;
      setSavedIdea(idea);
      setPayload(payloadFromIdea(idea));
      setError(null);
    }).catch((caught) => {
      if (active) setError(caught instanceof ApiRequestError ? caught.message : "This draft could not be opened.");
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [ideaId]);

  const setTextContext = (key: Exclude<keyof IdeaContext, "budget">, field: TextContextField) => {
    setPayload((current) => ({ ...current, context: { ...current.context, [key]: field } }));
  };

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    setSavedMessage(null);
    try {
      if (savedIdea) {
        updateKey.current ??= crypto.randomUUID();
        const updated = await updateIdea(savedIdea, payload, updateKey.current);
        setSavedIdea(updated);
        updateKey.current = null;
        setSavedMessage("Draft saved. The original version is unchanged.");
      } else {
        createKey.current ??= crypto.randomUUID();
        const created = await createIdea(payload, createKey.current);
        createKey.current = null;
        router.replace(`/ideas/${encodeURIComponent(created.id)}/edit`);
      }
    } catch (caught) {
      setError(caught instanceof ApiRequestError ? caught.message : "The draft could not be saved.");
    } finally {
      setSaving(false);
    }
  }

  if (loading) return <Card className="p-6" role="status">Loading saved draft…</Card>;
  if (ideaId && error && !savedIdea) return <Card className="p-6" role="alert">{error}<div className="mt-4"><Link href="/" className={button}>Back to ideas</Link></div></Card>;

  const labels: Array<[Exclude<keyof IdeaContext, "budget">, string]> = [
    ["customer", "Target customer or user"],
    ["region", "City, region, or country"],
    ["goal", "Goal or intended outcome"],
    ["stage", "Current stage"],
    ["skills_resources", "Available skills and resources"],
    ["constraints", "Constraints (time, access, regulation, or technology)"],
  ];

  return (
    <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_300px]">
      <Card className="p-5 sm:p-7">
        <h2 className="text-lg font-semibold">{savedIdea ? "Edit idea draft" : "Describe the idea"}</h2>
        <p className="mt-1 text-sm text-slate-500">Your information is saved locally. No analysis or research runs here.</p>
        {error && <div className="mt-5 flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-900" role="alert"><CircleAlert size={16} /> {error}</div>}
        {savedMessage && <div className="mt-5 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-900" role="status">{savedMessage}</div>}
        <form className="mt-6 space-y-6" onSubmit={save}>
          <section className="space-y-4">
            <h3 className="text-sm font-semibold uppercase tracking-wide text-slate-500">Idea details</h3>
            <label className="block text-sm font-medium">Idea title
              <input required maxLength={240} value={payload.title} onChange={(event) => { const title = event.currentTarget.value; setPayload((current) => ({ ...current, title })); }} className="mt-2 w-full rounded-xl border border-slate-200 px-3.5 py-3 text-sm outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100" />
            </label>
            <label className="block text-sm font-medium">Description
              <textarea required maxLength={20_000} value={payload.description} onChange={(event) => { const description = event.currentTarget.value; setPayload((current) => ({ ...current, description })); }} className="mt-2 min-h-32 w-full rounded-xl border border-slate-200 px-3.5 py-3 text-sm outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100" />
            </label>
            <label className="block text-sm font-medium">Category or type (optional)
              <input maxLength={80} value={payload.idea_type ?? ""} onChange={(event) => { const ideaType = event.currentTarget.value || null; setPayload((current) => ({ ...current, idea_type: ideaType })); }} className="mt-2 w-full rounded-xl border border-slate-200 px-3.5 py-3 text-sm outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100" />
            </label>
          </section>

          <section className="space-y-4 border-t border-slate-100 pt-6">
            <div><h3 className="text-sm font-semibold uppercase tracking-wide text-slate-500">Context</h3><p className="mt-1 text-sm text-slate-500">Known values, blank fields, and “I’m not sure yet” are stored separately.</p></div>
            <div className="grid gap-5 sm:grid-cols-2">
              {labels.slice(0, 2).map(([key, label]) => <TextContextInput key={key} label={label} field={payload.context[key]} onChange={(field) => setTextContext(key, field)} />)}
              <BudgetInput field={payload.context.budget} onChange={(budget) => setPayload((current) => ({ ...current, context: { ...current.context, budget } }))} />
              {labels.slice(2).map(([key, label]) => <TextContextInput key={key} label={label} field={payload.context[key]} onChange={(field) => setTextContext(key, field)} />)}
            </div>
          </section>

          <div className="flex flex-wrap justify-end gap-3 border-t border-slate-100 pt-5">
            <Link href="/" className={button}>Cancel</Link>
            <button type="submit" disabled={saving} className={primary}>
              {saving ? <LoaderCircle className="animate-spin" size={16} /> : <BookmarkCheck size={16} />}
              {saving ? "Saving…" : savedIdea ? "Save draft" : "Save idea"}
            </button>
          </div>
        </form>
      </Card>
      <aside className="space-y-4">
        <Card className="p-5"><h3 className="font-semibold">Your versions</h3><p className="mt-2 text-sm leading-6 text-slate-600">The first save creates an original snapshot. Editing updates only the current draft.</p>{savedIdea && <><p className="mt-3 text-xs text-slate-500">Draft revision {savedIdea.draft_revision}</p><Link href={`/ideas/${encodeURIComponent(savedIdea.id)}/clarification`} className={`${button} mt-4 w-full`}>Review missing context <ArrowRight size={15} /></Link></>}</Card>
        <Card className="p-5"><h3 className="font-semibold">No provider key needed</h3><p className="mt-2 text-sm leading-6 text-slate-600">Create, edit, and reopen ideas offline. Analysis features are not active in this phase.</p></Card>
      </aside>
    </div>
  );
}
