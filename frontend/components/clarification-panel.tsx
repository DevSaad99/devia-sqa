"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, CircleAlert, LoaderCircle, Save } from "lucide-react";
import { Card, button, primary } from "@/components/screen-states";
import {
  ApiRequestError,
  getOrCreateClarificationRound,
  saveClarificationAnswers,
  submitEvaluationClarifications,
  type ClarificationAnswerInput,
  type ClarificationChoice,
  type ClarificationRoundRecord,
} from "@/lib/api/client";

type DraftAnswer = {
  choice: ClarificationChoice | null;
  answer: string;
  amount: string;
  currency: string;
};

const choiceLabels: Record<ClarificationChoice, string> = {
  answered: "Answer",
  not_sure: "I’m not sure",
  skip: "Skip this question",
};

function answerDrafts(round: ClarificationRoundRecord): Record<string, DraftAnswer> {
  return Object.fromEntries(round.answers.map((answer) => [answer.question_id, {
    choice: answer.choice,
    answer: answer.answer ?? "",
    amount: answer.amount === null ? "" : String(answer.amount),
    currency: answer.currency ?? "",
  }]));
}

export function ClarificationPanel({ ideaId, evaluationId }: { ideaId: string; evaluationId?: string }) {
  const router = useRouter();
  const [round, setRound] = useState<ClarificationRoundRecord | null>(null);
  const [drafts, setDrafts] = useState<Record<string, DraftAnswer>>({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    void getOrCreateClarificationRound(ideaId).then((loaded) => {
      if (!active) return;
      setRound(loaded);
      setDrafts(answerDrafts(loaded));
    }).catch((caught) => {
      if (active) setError(caught instanceof ApiRequestError ? caught.message : "Clarifications could not be loaded.");
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [ideaId]);

  function updateDraft(questionId: string, change: Partial<DraftAnswer>) {
    setDrafts((current) => ({
      ...current,
      [questionId]: {
        ...(current[questionId] ?? {
        choice: null,
        answer: "",
        amount: "",
        currency: "",
        }),
        ...change,
      },
    }));
    setMessage(null);
  }

  async function saveAnswers() {
    if (!round) return;
    setError(null);
    setMessage(null);
    const notComplete = round.questions.find((question) => {
      const draft = drafts[question.question_id];
      if (!draft?.choice) return true;
      if (draft.choice !== "answered") return false;
      return question.field_key === "budget"
        ? !draft.amount || !draft.currency.trim()
        : !draft.answer.trim();
    });
    if (notComplete) {
      setError("Answer, mark not sure, or skip each question before saving.");
      return;
    }

    const answers: ClarificationAnswerInput[] = round.questions.map((question) => {
      const draft = drafts[question.question_id];
      if (draft.choice !== "answered") {
        return { question_id: question.question_id, choice: draft.choice as "skip" | "not_sure" };
      }
      if (question.field_key === "budget") {
        return {
          question_id: question.question_id,
          choice: "answered",
          amount: Number(draft.amount),
          currency: draft.currency.trim().toUpperCase(),
        };
      }
      return { question_id: question.question_id, choice: "answered", answer: draft.answer.trim() };
    });

    setSaving(true);
    try {
      if (evaluationId) {
        await submitEvaluationClarifications(evaluationId, round.id, answers);
        router.push(`/runs/${encodeURIComponent(evaluationId)}/activity`);
        return;
      }
      const saved = await saveClarificationAnswers(round.id, answers);
      setRound(saved);
      setDrafts(answerDrafts(saved));
      setMessage("Your answers and choices are saved with the idea context.");
    } catch (caught) {
      setError(caught instanceof ApiRequestError ? caught.message : "Answers could not be saved.");
    } finally {
      setSaving(false);
    }
  }

  if (loading) return <Card className="p-6" role="status">Loading saved context questions…</Card>;
  if (error && !round) return <Card className="p-6" role="alert">{error}</Card>;
  if (!round) return null;

  const locked = round.status === "complete";
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <Card className="p-5 sm:p-7">
        <p className="text-xs font-semibold uppercase tracking-wide text-blue-700">User-provided intake</p>
        <h2 className="mt-2 text-xl font-semibold">A few details can make the next steps more useful</h2>
        <p className="mt-2 text-sm leading-6 text-slate-600">
          These questions come from context fields you left unset. You can answer, skip, or mark any question “I’m not sure.”
          Skipping leaves the field unset; “not sure” is saved as a separate choice.
        </p>
        {error && <div className="mt-5 flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-900" role="alert"><CircleAlert size={16} />{error}</div>}
        {message && <p className="mt-5 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-900" role="status">{message}</p>}

        {round.questions.length === 0 ? (
          <div className="mt-6 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900" role="status">
            There are no unset context fields to clarify. Fields marked “I’m not sure” remain explicitly unknown.
          </div>
        ) : (
          <div className="mt-6 space-y-4">
            <p className="text-xs font-medium text-slate-500">{round.questions.length} question{round.questions.length === 1 ? "" : "s"} · maximum 5 per round</p>
            {round.questions.map((question, index) => {
              const draft = drafts[question.question_id] ?? { choice: null, answer: "", amount: "", currency: "" };
              return (
                <section key={question.question_id} className="rounded-xl border border-slate-200 p-4 sm:p-5">
                  <h3 className="text-sm font-semibold text-slate-900"><span className="mr-2 text-slate-400">{String(index + 1).padStart(2, "0")}</span>{question.prompt}</h3>
                  <p className="mt-2 text-xs leading-5 text-slate-500">Why it matters: {question.why_it_matters}</p>
                  {question.field_key === "budget" ? (
                    <div className="mt-4 grid gap-3 sm:grid-cols-[1fr_120px]">
                      <label className="text-xs font-medium text-slate-600">Amount
                        <input aria-label={`Answer ${index + 1} amount`} type="number" min="0" step="0.01" disabled={locked || draft.choice !== "answered"} value={draft.amount} onChange={(event) => updateDraft(question.question_id, { amount: event.currentTarget.value, choice: "answered" })} className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-2.5 text-sm disabled:bg-slate-50" />
                      </label>
                      <label className="text-xs font-medium text-slate-600">Currency
                        <input aria-label={`Answer ${index + 1} currency`} maxLength={3} disabled={locked || draft.choice !== "answered"} value={draft.currency} onChange={(event) => updateDraft(question.question_id, { currency: event.currentTarget.value.toUpperCase(), choice: "answered" })} className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-2.5 text-sm uppercase disabled:bg-slate-50" />
                      </label>
                    </div>
                  ) : (
                    <label className="mt-4 block text-xs font-medium text-slate-600">Your answer
                      <textarea aria-label={`Answer ${index + 1}`} disabled={locked || draft.choice !== "answered"} value={draft.answer} onChange={(event) => updateDraft(question.question_id, { answer: event.currentTarget.value, choice: "answered" })} className="mt-1 min-h-20 w-full rounded-lg border border-slate-200 p-3 text-sm disabled:bg-slate-50" />
                    </label>
                  )}
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    {(["answered", "not_sure", "skip"] as const).map((choice) => (
                      <button key={choice} type="button" disabled={locked} aria-pressed={draft.choice === choice} onClick={() => updateDraft(question.question_id, { choice, answer: "", amount: "", currency: "" })} className={`${button} ${draft.choice === choice ? "border-blue-300 bg-blue-50 text-blue-800" : ""}`}>
                        {choiceLabels[choice]}
                      </button>
                    ))}
                    {draft.choice && <span className="text-xs text-slate-500">Selected: {choiceLabels[draft.choice]}</span>}
                  </div>
                </section>
              );
            })}
          </div>
        )}

        <div className="mt-6 flex flex-wrap justify-between gap-3 border-t border-slate-100 pt-5">
          <Link href={`/ideas/${encodeURIComponent(ideaId)}/edit`} className={button}>Back to idea draft</Link>
          {round.questions.length > 0 && <button type="button" disabled={locked || saving} onClick={() => void saveAnswers()} className={primary}>
            {saving ? <LoaderCircle className="animate-spin" size={16} /> : <Save size={16} />}
            {saving ? "Saving…" : locked ? "Answers saved" : "Save answers"}
          </button>}
          {locked && <Link href={`/ideas/${encodeURIComponent(ideaId)}/overview`} className={button}>Continue <ArrowRight size={15} /></Link>}
        </div>
      </Card>
      <p className="px-1 text-xs text-slate-400">No AI or research is used to fill in your context. Only your answers update these fields.</p>
    </div>
  );
}
