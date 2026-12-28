/** The bodies of the two Needs you cards of wave 1.28 "really done", drawn
 * inside the one card shape (DecisionCard):
 *
 *   live_check          what was checked, where, and what the agent saw;
 *                       its Yes "It works" and its No "Something's
 *                       wrong..." (with a note) are the card's own buttons.
 *   project_production  "Where does <project> run once it's merged?":
 *                       "It runs here..." opens the form below in the card
 *                       (where it runs, how to tell a deploy is finished,
 *                       ten minutes after the merge by default); "Nothing
 *                       to deploy" and "Not now" are the card's No and its
 *                       quiet third answer.
 *
 * The same form is the project's page in Settings (screens/Project
 * ProductionCard), so both show and change the same answer. */

import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { btnClass } from "../ui/Button";
import { Field } from "../ui/Field";
import { Segment } from "../ui/Segment";
import { Icon } from "../../icons";
import {
  answerProblem,
  defaultAnswer,
  DEFAULT_MINUTES,
  READY_WORDS,
  readyLine,
  stepMark,
  type LiveCheckFacts,
  type ProductionAnswer,
  type ProductionSuggest,
  type ReadyBy,
} from "../../lib/workOpen";
import "./WorkCards.css";

/** What the live check looked at, step by step, and what the agent saw. */
export function LiveCheckBlock({ facts }: { facts: LiveCheckFacts }) {
  return (
    <div className="wc-live" data-testid="live-check">
      {facts.where && (
        <p className="wc-where">
          <span className="wc-label">Checked at</span> <span className="wc-where-text">{facts.where}</span>
        </p>
      )}
      {facts.steps.length > 0 && (
        <>
          <div className="wc-label" id={"wc-steps-" + facts.work_id}>
            What was checked
          </div>
          <ul className="wc-steps" aria-labelledby={"wc-steps-" + facts.work_id}>
            {facts.steps.map((s, i) => {
              const m = stepMark(s);
              return (
                <li key={i} className="wc-step" data-passed={s.passed === null ? "unknown" : String(s.passed)} data-person={s.person || undefined}>
                  <Icon name={m.icon} size={14} className="wc-mark" aria-label={m.words} />
                  <span className="wc-step-text">
                    {s.text}
                    {s.evidence && <span className="wc-evidence">{s.evidence}</span>}
                    {s.person && <span className="wc-evidence">Only you can check this one.</span>}
                  </span>
                </li>
              );
            })}
          </ul>
        </>
      )}
      {facts.saw && (
        <>
          <div className="wc-label">What the agent saw</div>
          <p className="wc-saw">{facts.saw}</p>
        </>
      )}
    </div>
  );
}

const READY_ORDER: readonly ReadyBy[] = ["minutes", "github", "url"];

/** Where a project runs and how to tell a deploy is finished. `initial`: a
 * stored answer, else the default (ten minutes after the merge). */
export function ProductionForm({
  slug,
  project,
  initial,
  suggest,
  onSave,
  onCancel,
  saveLabel = "Save",
  compact = false,
}: {
  slug: string;
  project: string;
  initial?: ProductionAnswer | null;
  /** The server's prefill and where it came from. */
  suggest?: ProductionSuggest | null;
  onSave(a: ProductionAnswer): void | Promise<void>;
  onCancel?(): void;
  saveLabel?: string;
  compact?: boolean;
}) {
  const start = initial && initial.kind === "runs" ? initial : { ...defaultAnswer(slug), where: suggest?.where || "" };
  const [a, setA] = useState<ProductionAnswer>({ ...start, slug, kind: "runs" });
  // The deploy rule is one line with its default; Change opens it.
  const [open, setOpen] = useState(start.ready !== "minutes" || start.minutes !== DEFAULT_MINUTES);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const id = useId();
  const whereRef = useRef<HTMLInputElement | null>(null);
  useEffect(() => whereRef.current?.focus(), []);
  const set = (p: Partial<ProductionAnswer>) => {
    setProblem("");
    setA((v) => ({ ...v, ...p }));
  };
  const submit = async (e?: FormEvent) => {
    e?.preventDefault();
    const why = answerProblem(a);
    if (why) {
      if (a.ready !== "minutes" || !Number.isFinite(a.minutes)) setOpen(true);
      return setProblem(why);
    }
    setBusy(true);
    try {
      await onSave(a);
    } catch (err) {
      setProblem(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };
  const onKey = (e: KeyboardEvent) => {
    // Keys typed here are words, never the card's answers.
    e.stopPropagation();
    if (e.key === "Escape" && onCancel) {
      e.preventDefault();
      onCancel();
    }
  };
  const prefilled = !!suggest?.where && a.where === suggest.where;
  return (
    <form className={"wc-prod ui-form-scope" + (compact ? " is-compact" : "")} onSubmit={submit} onKeyDown={onKey} aria-label={"Where " + project + " runs"}>
      <div className="wc-field">
        <label className="wc-label" id={id + "-where-l"} htmlFor={id + "-where"}>
          Where it runs
        </label>
        <Field
          id={id + "-where"}
          inputRef={whereRef}
          value={a.where}
          onChange={(v) => set({ where: v })}
          placeholder="https://shop.example.com, or a few words"
          autoComplete="off"
          aria-labelledby={id + "-where-l"}
          aria-describedby={id + "-where-help"}
        />
        <span className="wc-help" id={id + "-where-help"}>
          {prefilled ? "From " + (suggest!.from || "the repository") + ". Change it if it runs somewhere else." : "The address people use, or where it is deployed. No sign-in or key is ever asked for."}
        </span>
      </div>
      <div className="wc-field">
        <span className="wc-label" id={id + "-ready-l"}>
          How to tell a deploy is finished
        </span>
        {!open ? (
          <p className="wc-ready-line">
            <span id={id + "-ready-now"}>{readyLine(a)}</span>
            <span aria-hidden="true"> · </span>
            <button type="button" className="linklike wc-change" aria-describedby={id + "-ready-l " + id + "-ready-now"} onClick={() => setOpen(true)}>
              Change
            </button>
          </p>
        ) : (
          <>
            <Segment<ReadyBy>
              label="How to tell a deploy is finished"
              value={a.ready}
              onChange={(r) => set({ ready: r })}
              options={READY_ORDER.map((r) => ({ value: r, label: READY_WORDS[r].short }))}
            />
            <span className="wc-help">{READY_WORDS[a.ready].help}</span>
            {a.ready === "minutes" && (
              <span className="wc-sub">
                <Field
                  type="number"
                  min={1}
                  max={1440}
                  className="wc-minutes"
                  value={Number.isFinite(a.minutes) ? String(a.minutes) : ""}
                  onChange={(v) => set({ minutes: v === "" ? NaN : Math.round(Number(v)) })}
                  label="Minutes after the merge"
                  end="min"
                />
                <span className="wc-help">after the merge</span>
              </span>
            )}
            {a.ready === "url" && (
              <Field
                type="url"
                value={a.version_url}
                onChange={(v) => set({ version_url: v })}
                placeholder="https://shop.example.com/version"
                label="Version address"
                autoComplete="off"
              />
            )}
          </>
        )}
      </div>
      {problem && (
        <p className="wc-problem" role="alert">
          {problem}
        </p>
      )}
      <div className="wc-acts">
        {onCancel && (
          <button type="button" className={btnClass("secondary", compact ? "sm" : "md")} onClick={onCancel}>
            Cancel
          </button>
        )}
        <button type="submit" className={btnClass("primary", compact ? "sm" : "md")} disabled={busy}>
          {saveLabel}
        </button>
      </div>
    </form>
  );
}
