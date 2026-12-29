/** Routes › Saved, the editor (SPEC §7.2): a saved route edited as a list of
 * rows, never on a canvas.
 *
 *   title       rename in place, with Show in New ★ (a switch: the route
 *               joins or leaves the route picker's chips, POST
 *               /api/flights/plans/starred) and ⋯
 *   what it does   ONE sentence (lib/routeDoes), then the picker's own
 *               preview words ("5 stops · asks you once, at green CI", the
 *               server's `needs_you`), so a star or an edit shows there
 *   facts       one quiet line when there is something to say: used by
 *               (default at New, a ticket source, the sessions on it now)
 *               and how long a run usually takes (RouteSide `RouteFacts`);
 *               nothing when there is not
 *   Starts      one sentence that opens to edit: "Starts by hand · Change"
 *               (RouteStarts)
 *   stop rows   the stops, drawn ONCE (the line of circles is the Canvas's):
 *               name and one whole line of what it does, wrapped, never cut;
 *               the grip and ⋯ show on hover or focus.
 *               Drag to reorder, `+` between rows, ⋯ per row (Move up, Move
 *               down, Duplicate, Pause before it, Remove). A row opens in
 *               place with what matters: the kind's own first fields (StopField,
 *               shared with the stop dialog), **If it fails** `Stop and ask me
 *               · Let the agent fix it · Skip`, **Fix attempts** (with Let the
 *               agent fix it), **Pause before it**; the rest under **More
 *               settings** (the stop's name, give up after, run again when 1–3
 *               fail, Only when…)
 *   + Add a stop   the stop catalog (every kind, grouped, the most used first)
 *
 * Every change writes the saved route at once (a typed field after a short
 * pause): POST /api/flights/plans, the same call the canvas's Save made. The
 * four built-in lane routes are fixed: drawn read-only with Duplicate.
 *
 * `SavedRoutes` is the whole Saved tab: the list (RouteList), the editor
 * (two columns: the right column of facts went into the facts line), and
 * New route's Blank / Describe it / Duplicate. */

import { pageWords } from "../../words";
import { useCallback, useEffect, useMemo, useRef, useState, type DragEvent, type ReactNode } from "react";
import { api } from "../../api/client";
import { Icon, stepIconKind, stopIconName } from "../../icons";
import { errMsg } from "../../lib/format";
import { toast } from "../../lib/toast";
import {
  blankPlan,
  defaultOnFail,
  duplicateStep,
  fieldOptions,
  isLive,
  moveStep,
  newStep,
  stopsBefore,
  toggleHalt,
  withConfig,
  type FlightPlan,
  type FlightStep,
  type OnFail,
  type StepKindDef,
  type StepKindField,
} from "../../lib/flights";
import { describeSteps, refreshFlights, savePlanResult } from "../../lib/flightsApi";
import { canFail, stopDoes } from "../../lib/stopEditing";
import type { CatalogDrop } from "../../lib/stopCatalog";
import { useFlightKinds, useFlightPlans, useInstances } from "../../state/queries";
import { StopField, WhenField, choiceLabel, cleanLabel, fieldState, kindName } from "../flights/StopParts";
import { StopCatalog } from "../flights/StopCatalog";
import { Button } from "../ui/Button";
import { Confirm } from "../ui/Confirm";
import { Dialog } from "../ui/Dialog";
import { Empty } from "../ui/Empty";
import { Field } from "../ui/Field";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { Segment } from "../ui/Segment";
import { Switch } from "../ui/Switch";
import { MAX_CHIPS, routePreview, starredRoutes } from "./RoutePicker";
import { ImportRoutesDialog, RouteMoreButton } from "./RouteFileIO";
import { RouteListView, isFixedRoute, type RouteSession } from "./RouteList";
import { runWhere } from "./RunningList";
import { RouteFacts, routeDoes } from "./RouteSide";
import { RouteStarts } from "./RouteStarts";
import "./routeEditor.css";

// ---- pure helpers (tested in __tests__/routeEditor.test.ts) -----------------

/** What Save sends: the route as the editor owns it. The picker's place
 * (`starred`, `order`) is left out so the server keeps it (flights
 * `_keep_star`); what the list GET adds (`needs_you`, `runs`, `lane`) is not
 * the route's to send back. */

/** The most stops a saved route holds: the server's MAX_STEPS
 * (backend/web/core/flights.py), which refuses a save past it. */
export const ROUTE_MAX_STOPS = 40;

/** Why adding `adding` stops to a route of `have` would pass the limit, or "". */
export function stopsOverLimit(have: number, adding: number): string {
  if (have + adding <= ROUTE_MAX_STOPS) return "";
  if (adding === 1 && have >= ROUTE_MAX_STOPS) return `A route has at most ${ROUTE_MAX_STOPS} stops.`;
  return `A route has at most ${ROUTE_MAX_STOPS} stops: this one has ${have}, and that adds ${adding}.`;
}
export function routeBody(p: FlightPlan): FlightPlan {
  const { starred: _s, order: _o, needs_you: _n, lane: _l, ...rest } = p as FlightPlan & { runs?: unknown };
  delete (rest as { runs?: unknown }).runs;
  return rest as FlightPlan;
}

/** If it fails, as the row offers it: three choices (SPEC §7.2). "Stop and
 * ask me" is the route stopping on the failure, whichever of the two
 * stopping words the stop holds (halt: red, Retry or Skip; you: amber). */
export type FailChoice = "ask" | "agent" | "skip";

export const FAIL_CHOICES: { value: FailChoice; label: string }[] = [
  { value: "ask", label: "Stop and ask me" },
  { value: "agent", label: "Let the agent fix it" },
  { value: "skip", label: "Skip" },
];

export function failChoiceOf(onFail: OnFail): FailChoice {
  return onFail === "agent" ? "agent" : onFail === "skip" ? "skip" : "ask";
}

/** The stop's on_fail for a choice; "Stop and ask me" keeps a stop that
 * already waits on you as it is. */
export function onFailOf(choice: FailChoice, current: OnFail): OnFail {
  if (choice === "agent" || choice === "skip") return choice;
  return current === "you" ? "you" : "halt";
}

/** How many times the agent may fix a failure before the route asks you
 * (backend flights.fix_round_limit: a Review its own `rounds`, else 2). */
export function fixAttempts(step: Pick<FlightStep, "kind" | "config">): number {
  if (step.kind === "review") {
    const n = Number(step.config?.rounds);
    return Number.isFinite(n) && n > 0 ? Math.round(n) : 3;
  }
  return 2;
}

export function fixAttemptsWords(step: Pick<FlightStep, "kind" | "config">): string {
  return fixAttempts(step) + " at most, then it asks you";
}

/** Fields that wait under More settings whatever their place: how long
 * before it gives up, running failures again, the slower knobs. */
const MORE_FIELD = /^(timeout_minutes|rerun_failures|wait_limits|every_seconds|reviewer_wait_minutes|quiet_minutes|max_rounds|ready_minutes|stop_command|headers|body|webhook|fence_only|report_back|keep|unresolved)$/;
/** At most this many of a kind's own fields show on the open row. */
export const ROW_FIELDS = 2;

/** A kind's fields split between the open row and More settings. */
export function splitFields(step: Pick<FlightStep, "kind" | "config">, def: Pick<StepKindDef, "fields"> | undefined): { main: StepKindField[]; more: StepKindField[] } {
  const shown = (def?.fields || []).filter((f) => !fieldState(step, f).hidden);
  const main: StepKindField[] = [];
  const more: StepKindField[] = [];
  for (const f of shown) (main.length < ROW_FIELDS && !MORE_FIELD.test(f.name) ? main : more).push(f);
  return { main, more };
}

/** A fresh step id not in `taken` ("s1", "s2"…). */
function freshId(taken: Set<string>): string {
  let n = taken.size + 1;
  while (taken.has("s" + n)) n++;
  taken.add("s" + n);
  return "s" + n;
}

/** `add` put into `steps` at `at`, each under a fresh id (what a stop IS:
 * kind, title, config, on_fail, a halt point and its condition). */
export function insertSteps(steps: readonly FlightStep[], at: number, add: readonly FlightStep[]): FlightStep[] {
  const taken = new Set(steps.map((s) => s.id));
  const fresh = add.map((s) => {
    const out: FlightStep = { id: freshId(taken), kind: s.kind, title: s.title, config: JSON.parse(JSON.stringify(s.config || {})), on_fail: s.on_fail || "halt" };
    if (s.halt) out.halt = true;
    if (s.when) out.when = s.when;
    return out;
  });
  const out = steps.slice();
  out.splice(Math.max(0, Math.min(out.length, at)), 0, ...fresh);
  return out;
}

/** The picker's routes with `id` in (at the end) or out: the ids to POST, or
 * the reason it can't be done. */
export function starIds(plans: readonly FlightPlan[], id: string, on: boolean): { ids: string[]; why: string } {
  const ids = starredRoutes(plans).map((p) => p.id).filter((x) => x !== id);
  if (!on) return { ids, why: "" };
  if (ids.length >= MAX_CHIPS) return { ids, why: "At most " + MAX_CHIPS + " routes fit in the picker. Take one out first." };
  return { ids: [...ids, id], why: "" };
}

/** Words → stop, for "Describe it" when no model can answer on this computer:
 * the first rule a phrase matches. Order matters (an "open a PR" is not a
 * push; "merge when green" is not CI). */
const WORD_RULES: Array<{ re: RegExp; kind: string; title?: string; config?: Record<string, unknown> }> = [
  { re: /\b(pr|pull request|merge request)\b/i, kind: "ship", title: "Open a PR", config: { lane: "pr" } },
  { re: /\bmerge\b/i, kind: "ship", title: "Merge when green", config: { lane: "merge" } },
  { re: /\bpush\b/i, kind: "ship", title: "Push", config: { lane: "push" } },
  { re: /\bcommit\b/i, kind: "ship", title: "Commit", config: { lane: "commit" } },
  { re: /\b(second opinion|review|reviewed)\b/i, kind: "review" },
  { re: /\b(tests?|testing)\b/i, kind: "test" },
  { re: /\b(ci|checks?|green)\b/i, kind: "checks", title: "Wait for green CI" },
  { re: /\b(verify|try it|click through)\b/i, kind: "verify" },
  { re: /\bscreenshots?\b/i, kind: "screenshot" },
  { re: /\bpreview\b/i, kind: "preview" },
  { re: /\b(notify|ping|tell me)\b/i, kind: "notify" },
  { re: /\b(wait for me|look it over|look over|approve|ask me|check with me)\b/i, kind: "you" },
  { re: /\b(sync|rebase)\b/i, kind: "sync" },
  { re: /\b(finish|clean up|land)\b/i, kind: "land" },
  { re: /\b(agent|work|code|build|fix|implement|write)\b/i, kind: "agent" },
];

/** "test, review, open a PR" → three stops, from the words alone. Phrases
 * split on commas, "then", "and", arrows; one that names no stop is left out. */
export function draftFromWords(text: string, kinds: readonly StepKindDef[] | null | undefined): FlightStep[] {
  const out: FlightStep[] = [];
  const phrases = text.split(/,|;|→|->|\bthen\b|\band\b/i).map((s) => s.trim()).filter(Boolean);
  for (const phrase of phrases) {
    const rule = WORD_RULES.find((r) => r.re.test(phrase));
    if (!rule) continue;
    const def = kinds?.find((k) => k.kind === rule.kind);
    const taken = out.map((s) => s.id);
    const base: FlightStep = def ? newStep(def, taken) : { id: "s" + (out.length + 1), kind: rule.kind, title: rule.title || phrase, config: {}, on_fail: "halt" };
    out.push({ ...base, title: rule.title || base.title, config: { ...base.config, ...(rule.config || {}) } });
  }
  return out;
}

/** A route's name from the sentence it was described in. */
export function nameFromWords(text: string): string {
  const t = text.trim().replace(/\s+/g, " ").replace(/[.!]+$/, "");
  const cut = t.length > 48 ? t.slice(0, 47).trimEnd() + "…" : t;
  return cut ? cut.charAt(0).toUpperCase() + cut.slice(1) : "New route";
}

/** A copy of a route to save as a new one ("Ship it" → "Ship it (copy)"):
 * never built in, never in the picker, by hand. */
export function duplicateOf(p: FlightPlan, plans: readonly Pick<FlightPlan, "name">[]): FlightPlan {
  const names = new Set(plans.map((x) => x.name));
  let name = p.name + " (copy)";
  for (let n = 2; names.has(name); n++) name = p.name + " (copy " + n + ")";
  return {
    ...blankPlan(),
    name,
    description: p.description,
    session: { ...p.session },
    steps: insertSteps([], 0, p.steps),
  };
}

/** A session's route that waits on you (a stop, a failure, a pause): the
 * list's mark says so. */
const WAITS_ON_YOU = new Set(["halted", "waiting_you", "paused"]);

// ---- the rows -----------------------------------------------------------------

type StepPatch = Partial<FlightStep>;

function StopRowMenu(p: { index: number; count: number; step: FlightStep; onMove(to: number): void; onDuplicate(): void; onHalt(): void; onRemove(): void }) {
  const m = useMenuTrigger();
  const [asking, setAsking] = useState(false);
  const entries: MenuEntry[] = [
    { id: "up", label: "Move up", icon: "chev-u", disabled: p.index === 0 ? "already first" : undefined, onSelect: () => p.onMove(p.index - 1) },
    { id: "down", label: "Move down", icon: "chev-d", disabled: p.index === p.count - 1 ? "already last" : undefined, onSelect: () => p.onMove(p.index + 1) },
    { id: "dup", label: "Duplicate", icon: "copy", onSelect: p.onDuplicate },
    { id: "halt", label: "Pause before it", icon: "pause", checked: !!p.step.halt, onSelect: p.onHalt },
    // A danger row asks first (SPEC §4.7): the Confirm below removes.
    { id: "remove", label: "Remove", icon: "trash", danger: true, disabled: p.count <= 1 ? "a route needs one stop" : undefined, onSelect: () => setAsking(true) },
  ];
  return (
    <>
      <Button variant="ghost" size="sm" icon="more" aria-label={"More for " + p.step.title} title="More" className="re-row-more" {...m.triggerProps} />
      {m.open && <Menu label={"Stop: " + p.step.title} entries={entries} {...m.menuProps} align="end" />}
      {asking && (
        <Confirm
          title={"Remove the stop “" + p.step.title + "”?"}
          body="The route keeps its other stops. Add it again from Add a stop."
          verb="Remove stop"
          destructive
          onCancel={() => setAsking(false)}
          onConfirm={() => {
            setAsking(false);
            p.onRemove();
          }}
        />
      )}
    </>
  );
}

/** The open row: the 3–4 settings that matter, the rest under More settings. */
function StopSettings({ step, def, steps, onChange }: { step: FlightStep; def: StepKindDef | undefined; steps: readonly FlightStep[]; onChange(patch: StepPatch, delay?: number): void }) {
  const [more, setMore] = useState(false);
  const { main, more: moreFields } = splitFields(step, def);
  const onFail = (step.on_fail || defaultOnFail(def)) as OnFail;
  const setField = (f: StepKindField, v: unknown) => onChange(withConfig(step, { ...step.config, [f.name]: v }), typeof v === "string" && f.type !== "select" ? 600 : 0);
  const field = (f: StepKindField) => {
    const v = step.config?.[f.name] === undefined ? f.default : step.config?.[f.name];
    // A choice and a switch read as the other settings: label left, the
    // ui/ control right. Text, numbers and durations are StopField's.
    if (f.type === "select" && !f.dynamic && fieldOptions(f).length > 0)
      return (
        <div className="re-set" key={f.name}>
          <span className="re-set-label">{cleanLabel(f)}</span>
          <Segment
            label={cleanLabel(f)}
            options={fieldOptions(f).map((o) => ({ value: o.value, label: choiceLabel(f.name, o.value, o.label, step.kind) }))}
            value={String(v ?? "")}
            onChange={(x) => setField(f, x)}
          />
        </div>
      );
    if (f.type === "bool")
      return (
        <div className="re-set" key={f.name}>
          <span className="re-set-label">{cleanLabel(f)}</span>
          <Switch label={cleanLabel(f)} checked={!!v} onChange={(x) => setField(f, x)} />
        </div>
      );
    return (
      <div className="re-fld" key={f.name}>
        <StopField
          f={f}
          kind={step.kind}
          value={step.config?.[f.name]}
          choices={f.dynamic === "stops_before" ? stopsBefore(steps, step) : undefined}
          hint={fieldState(step, f).hint}
          dim={fieldState(step, f).dim}
          onChange={(x) => setField(f, x)}
        />
      </div>
    );
  };
  return (
    <div className="re-open" onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>
      {main.length > 0 && <div className="re-open-fields">{main.map(field)}</div>}
      {canFail(step.kind, [def]) && (
        <div className="re-set">
          <span className="re-set-label">If it fails</span>
          <Segment label="If it fails" options={FAIL_CHOICES} value={failChoiceOf(onFail)} onChange={(c) => onChange({ on_fail: onFailOf(c, onFail) })} />
        </div>
      )}
      {onFail === "agent" && (
        <div className="re-set">
          <span className="re-set-label">Fix attempts</span>
          <span className="re-set-value">{fixAttemptsWords(step)}</span>
        </div>
      )}
      <div className="re-set">
        <span className="re-set-label">Pause before it</span>
        <Switch label="Pause before it" checked={!!step.halt} onChange={(on) => onChange(on ? { halt: true } : { halt: undefined })} />
      </div>
      <button type="button" className="re-more-toggle" aria-expanded={more} onClick={() => setMore((m) => !m)}>
        <Icon name={more ? "chev-d" : "chev-r"} size={12} />
        <span>
          More settings{!more && <span className="re-more-hint">{": " + moreHint(moreFields)}</span>}
        </span>
      </button>
      {more && (
        <div className="re-more">
          <div className="re-set">
            <span className="re-set-label">Name</span>
            <Field label="Stop name" value={step.title} onChange={(t) => onChange({ title: t }, 600)} className="re-name" />
          </div>
          {moreFields.map(field)}
          <WhenField
            value={step.when || ""}
            onChange={(w) => onChange({ when: w || undefined }, 600)}
            hint="Empty: always runs. When false, the stop is skipped and the route goes on."
          />
        </div>
      )}
    </div>
  );
}

function moreHint(fields: readonly StepKindField[]): string {
  const words = fields.slice(0, 2).map((f) => f.label.replace(/\s*\(.*\)$/, "").toLowerCase());
  return [...words, "only when…"].join(", ");
}

// ---- the editor ---------------------------------------------------------------

export type RouteEditorProps = {
  plan: FlightPlan;
  plans: readonly FlightPlan[];
  kinds: readonly StepKindDef[] | null | undefined;
  /** Duplicate this route (the fixed routes' only action). */
  onDuplicate(id: string): void;
  /** The row open on mount (tests). */
  initialOpen?: string;
  /** The facts line under the title (RouteSide `RouteFacts`; it reads the
   * server, so the Saved tab passes it in). */
  facts?: ReactNode;
  /** Close the route: back to the list alone. */
  onClose?(): void;
};

export function RouteEditor({ plan, plans, kinds, onDuplicate, initialOpen, facts, onClose }: RouteEditorProps) {
  const fixed = isFixedRoute(plan);
  const [draft, setDraft] = useState<FlightPlan>(plan);
  const [open, setOpen] = useState<string | null>(initialOpen ?? null);
  const [error, setError] = useState("");
  const [status, setStatus] = useState<"" | "saving" | "saved">("");
  const [catalogAt, setCatalogAt] = useState<number | null>(null);
  /** The stop just added: focus goes to its row once the catalog has closed
   * (judge 9, finding 7: focus went back to Add a stop, so a stray space
   * opened the catalog again, letters became its search and Enter added a
   * stop nobody chose). */
  const [focusStep, setFocusStep] = useState<string | null>(null);
  const editorRef = useRef<HTMLElement | null>(null);
  useEffect(() => {
    if (!focusStep) return;
    // After the catalog's own focus-back (its unmount), so this one wins.
    const t = setTimeout(() => {
      const row = editorRef.current?.querySelector<HTMLElement>('.re-row[data-step="' + CSS.escape(focusStep) + '"] .re-row-main');
      row?.focus({ preventScroll: true });
      row?.scrollIntoView?.({ block: "nearest" });
      setFocusStep(null);
    }, 0);
    return () => clearTimeout(t);
  }, [focusStep]);
  const [drag, setDrag] = useState<{ from: number; over: number } | null>(null);
  const latest = useRef(draft);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pending = useRef(false);

  const save = useCallback(async () => {
    timer.current = null;
    const body = latest.current;
    setStatus("saving");
    const res = await savePlanResult(routeBody(body));
    if (latest.current === body) pending.current = false;
    if (res.plan) {
      setError("");
      setStatus("saved");
    } else {
      setError(res.detail || res.error || "The route could not be saved.");
      setStatus("");
    }
  }, []);

  // The server's copy wins while nothing is waiting to be saved.
  useEffect(() => {
    if (!pending.current) {
      latest.current = plan;
      setDraft(plan);
    }
  }, [plan]);
  // Another route picked: anything typed into this one is saved first.
  useEffect(() => {
    setOpen(initialOpen ?? null);
    setError("");
    setStatus("");
    return () => {
      if (timer.current) {
        clearTimeout(timer.current);
        void save();
      }
    };
  }, [plan.id, initialOpen, save]);

  const commit = (next: FlightPlan, delay = 0) => {
    if (fixed) return;
    latest.current = next;
    pending.current = true;
    setDraft(next);
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => void save(), delay);
  };
  const setSteps = (steps: FlightStep[]) => commit({ ...latest.current, steps });
  const patchStep = (i: number, patch: StepPatch, delay = 0) => {
    const steps = latest.current.steps.slice();
    const merged = { ...steps[i], ...patch };
    for (const k of Object.keys(patch) as (keyof FlightStep)[]) if (patch[k] === undefined) delete merged[k];
    steps[i] = merged;
    commit({ ...latest.current, steps }, delay);
  };

  const addFromCatalog = (drop: CatalogDrop) => {
    const at = catalogAt ?? latest.current.steps.length;
    setCatalogAt(null);
    // Past the server's limit the save is refused: say so here, add nothing.
    const adding = "kind" in drop ? 1 : (plans.find((p) => p.id === drop.planId)?.steps.length ?? 0);
    const over = stopsOverLimit(latest.current.steps.length, adding);
    if (over) {
      setError(over);
      return;
    }
    if ("kind" in drop) {
      const def = kinds?.find((k) => k.kind === drop.kind);
      if (!def) return;
      const step = newStep(def, latest.current.steps.map((s) => s.id), drop.config);
      const steps = insertSteps(latest.current.steps, at, [step]);
      setSteps(steps);
      setOpen(steps[at]?.id ?? null);
      setFocusStep(steps[at]?.id ?? null);
      return;
    }
    const src = plans.find((p) => p.id === drop.planId);
    if (src) {
      const steps = insertSteps(latest.current.steps, at, src.steps);
      setSteps(steps);
      setFocusStep(steps[at]?.id ?? null);
    }
  };

  const toggleStar = async (on: boolean) => {
    const { ids, why } = starIds(plans, plan.id, on);
    if (why) {
      setError(why);
      return;
    }
    try {
      await api("/api/flights/plans/starred", { json: { ids } });
      setError("");
    } catch (err) {
      setError(errMsg(err));
    }
    void refreshFlights();
  };

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    if (!drag) return;
    const to = drag.over > drag.from ? drag.over - 1 : drag.over;
    setDrag(null);
    if (to !== drag.from) setSteps(moveStep(latest.current.steps, drag.from, to));
  };
  const overRow = (e: DragEvent<HTMLElement>, i: number) => {
    if (!drag) return;
    e.preventDefault();
    const r = e.currentTarget.getBoundingClientRect();
    const over = e.clientY > r.top + r.height / 2 ? i + 1 : i;
    if (over !== drag.over) setDrag({ ...drag, over });
  };

  // The picker's preview: "11 stops · asks you once, at green CI". When the
  // sentence is said from the stops it already says when it asks.
  const preview = useMemo(() => routePreview(plan.id, plans, kinds), [plan.id, plans, kinds]);
  const tail = !preview ? "" : (draft.description || "").trim() ? preview.text : preview.text.split(" · ")[0];
  const steps = draft.steps;
  const full = steps.length >= ROUTE_MAX_STOPS;
  const fullWhy = `A route has at most ${ROUTE_MAX_STOPS} stops`;
  const kindOf = (k: string) => kinds?.find((d) => d.kind === k);
  const plus = (at: number): ReactNode =>
    fixed ? null : (
      <div className={"re-plus" + (drag && drag.over === at ? " re-plus-drop" : "")}>
        <button type="button" className="re-plus-btn" disabled={full} aria-label="Add a stop here" title={full ? fullWhy : "Add a stop here"} onClick={() => setCatalogAt(at)}>
          <Icon name="plus" size={12} />
        </button>
      </div>
    );

  return (
    <section ref={editorRef} className="re-editor" aria-label={"Route: " + draft.name} data-route={plan.id}>
      <header className="re-head">
        {fixed ? (
          <h1 className="re-title">{draft.name}</h1>
        ) : (
          // The name is a field: a pencil says so before it is clicked
          // (newcomer judge 4, finding 10). A click on the pencil goes to it.
          <label className="re-title-edit" title="Rename this route">
            {/* A textarea of one line, so a long name wraps, never cut; Enter
                ends the edit (a name has no line breaks). */}
            <textarea
              className="re-title re-title-input"
              aria-label="Route name"
              rows={1}
              spellCheck={false}
              value={draft.name}
              onChange={(e) => commit({ ...latest.current, name: e.target.value.replace(/[\r\n]+/g, " ") }, 600)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  e.currentTarget.blur();
                }
              }}
              onBlur={() => {
                if (!latest.current.name.trim()) commit({ ...latest.current, name: plan.name || "New route" });
              }}
            />
            <Icon name="edit" size={14} className="re-title-pencil" />
          </label>
        )}
        <span className="re-status" role="status" aria-live="polite">
          {status === "saving" ? "Saving…" : status === "saved" ? "Saved" : ""}
        </span>
        {/* Judge 2 N9: "In the picker" read twice; New is where the chips are. */}
        <label className="re-star" title="Offer this route as a choice when you start a session in New">
          <Icon name="star" size={14} /> Show in New
          <Switch label="Show in New" checked={!!plan.starred} onChange={(on) => void toggleStar(on)} />
        </label>
        <RouteMoreButton plan={plan} />
        {onClose && <Button variant="ghost" size="sm" icon="x" aria-label="Close this route" title="Close this route: back to all routes" className="re-close" onClick={onClose} />}
      </header>
      {/* What it does, in one sentence; how many stops and when it asks you
          after it, as the picker's preview says (a route's own description
          does not say when it asks). */}
      <p className="re-does">
        {routeDoes(draft)}
        {tail && <span className="re-does-count">{" " + tail + "."}</span>}
      </p>
      {facts}
      <RouteStarts key={plan.id} plan={draft} fixed={fixed} onChange={(p, delay) => commit({ ...latest.current, ...p }, delay)} />
      {fixed && (
        <div className="re-fixed">
          <span>Built in and fixed: it does one thing, the same way everywhere. Duplicate it to make a route of your own.</span>
          <Button size="sm" icon="copy" onClick={() => onDuplicate(plan.id)}>
            Duplicate
          </Button>
        </div>
      )}
      {error && (
        <p className="re-error" role="alert">
          {error}
        </p>
      )}
      <ol className="re-rows" onDragOver={(e) => drag && e.preventDefault()} onDrop={onDrop}>
        {steps.map((s, i) => {
          const def = kindOf(s.kind);
          const isOpen = open === s.id && !fixed;
          const you = s.kind === "you" || !!s.halt;
          return (
            <li key={s.id} className="re-row-wrap">
              {i > 0 && plus(i)}
              <div
                className={"re-row" + (isOpen ? " re-row-open" : "") + (drag?.from === i ? " re-row-dragging" : "")}
                data-step={s.id}
                draggable={!fixed}
                onDragStart={(e) => {
                  e.dataTransfer.effectAllowed = "move";
                  e.dataTransfer.setData("text/plain", s.id);
                  setDrag({ from: i, over: i });
                }}
                onDragEnd={() => setDrag(null)}
                onDragOver={(e) => overRow(e, i)}
              >
                <button
                  type="button"
                  className="re-row-main"
                  aria-expanded={fixed ? undefined : isOpen}
                  disabled={fixed}
                  onClick={() => setOpen(isOpen ? null : s.id)}
                >
                  {!fixed && (
                    <span className="re-grip" aria-hidden="true">
                      <Icon name="grip" size={14} />
                    </span>
                  )}
                  <span className="re-row-glyph">
                    <Icon name={glyphOf(s)} size={14} />
                  </span>
                  <span className="re-row-text">
                    <span className="re-row-title">{s.title}</span>
                    <span className="re-row-help">{stopDoes(s, steps.slice(0, i), true) || def?.summary || kindName(def, s.kind)}</span>
                  </span>
                  {you && (
                    <span className="re-row-you">
                      <Icon name={s.halt ? "pause" : "stop-you"} size={12} /> {s.halt ? "pauses before it" : "needs you"}
                    </span>
                  )}
                </button>
                {!fixed && (
                  <StopRowMenu
                    index={i}
                    count={steps.length}
                    step={s}
                    onMove={(to) => setSteps(moveStep(latest.current.steps, i, to))}
                    onDuplicate={() => setSteps(duplicateStep(latest.current.steps, i))}
                    onHalt={() => setSteps(toggleHalt(latest.current.steps, i))}
                    onRemove={() => {
                      if (open === s.id) setOpen(null);
                      setSteps(latest.current.steps.filter((_, j) => j !== i));
                    }}
                  />
                )}
                {isOpen && <StopSettings step={s} def={def} steps={steps} onChange={(patch, delay) => patchStep(i, patch, delay)} />}
              </div>
            </li>
          );
        })}
      </ol>
      {!fixed && (
        <div className={"re-add" + (drag && drag.over === steps.length ? " re-plus-drop" : "")}>
          <Button variant="quiet" icon="plus" disabled={full} title={full ? fullWhy : undefined} onClick={() => setCatalogAt(steps.length)}>
            Add a stop
          </Button>
        </div>
      )}
      {catalogAt !== null && kinds && (
        <StopCatalog kinds={kinds} plans={plans.filter((p) => p.id !== plan.id && p.steps.length > 0)} onAdd={addFromCatalog} onClose={() => setCatalogAt(null)} />
      )}
    </section>
  );
}

function glyphOf(s: FlightStep) {
  return stopIconName(stepIconKind(s));
}

// ---- Describe it --------------------------------------------------------------

export function DescribeRouteDialog({ kinds, onCancel, onDrafted }: { kinds: readonly StepKindDef[] | null | undefined; onCancel(): void; onDrafted(name: string, steps: FlightStep[]): void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [why, setWhy] = useState("");
  const run = async () => {
    const t = text.trim();
    if (!t || busy) return;
    setBusy(true);
    setWhy("");
    let steps: FlightStep[] = [];
    try {
      steps = await describeSteps(t, "plan");
    } catch {
      // No model on this computer, or it could not answer: read the words.
    }
    if (!steps.length) steps = draftFromWords(t, kinds);
    setBusy(false);
    if (!steps.length) {
      setWhy("No stops found in that. Name them in order, like: test, review, open a PR.");
      return;
    }
    onDrafted(nameFromWords(t), steps);
  };
  return (
    <Dialog
      size="M"
      title="Describe a route"
      purpose="Say what should happen after the agent is done, in order. You can change every stop after."
      onCancel={onCancel}
      verb={{ label: busy ? "Drafting…" : "Draft the route", onRun: () => void run(), disabled: busy || !text.trim() }}
    >
      <Field label="What the route does" value={text} onChange={setText} placeholder="test, review, open a PR" autoFocus />
      {why && (
        <p className="re-error" role="alert">
          {why}
        </p>
      )}
    </Dialog>
  );
}

// ---- the Saved tab ------------------------------------------------------------

/** The Saved tab: the list, the picked route's editor, New route. */
export function SavedRoutes({ picked, onPick }: { picked: string; onPick(id: string): void }) {
  const { data: plans, isLoading } = useFlightPlans();
  const { data: kinds } = useFlightKinds();
  const { data: instances } = useInstances();
  const [describing, setDescribing] = useState(false);
  const [importing, setImporting] = useState(false);
  const list = plans || [];
  // None picked: the list alone, wide, with what runs now on top (the
  // owner, 29 Dec: "the 3 columns on the routes page looks bad"). Picked:
  // the list, narrow, and that one route. Never a third part.
  const plan = list.find((p) => p.id === picked) || null;
  const running = useMemo(() => {
    const all = new Map<string, number>();
    const waiting = new Map<string, number>();
    const sessions = new Map<string, RouteSession[]>();
    for (const i of instances || []) {
      if (!i.flight || !isLive(i.flight)) continue;
      const name = i.flight.plan_name || "";
      const waits = WAITS_ON_YOU.has(i.flight.state);
      all.set(name, (all.get(name) || 0) + 1);
      if (waits) waiting.set(name, (waiting.get(name) || 0) + 1);
      sessions.set(name, [...(sessions.get(name) || []), { title: i.title, where: runWhere(i.flight), waits }]);
    }
    return { all, waiting, sessions };
  }, [instances]);

  const create = async (p: FlightPlan, what: string) => {
    const res = await savePlanResult(routeBody(p));
    if (res.plan) {
      onPick(res.plan.id);
      toast(what + " “" + res.plan.name + "”");
    } else toast(res.detail || "The route could not be saved.", { error: true });
  };
  const blank = () => {
    const def = kinds?.find((k) => k.kind === "agent");
    const steps = def ? [newStep(def, [])] : [{ id: "s1", kind: "agent", title: "Agent works", config: {}, on_fail: "halt" as OnFail }];
    void create({ ...blankPlan(), steps }, "Made");
  };
  const duplicate = (id: string) => {
    const src = list.find((p) => p.id === id);
    if (src) void create(duplicateOf(src, list), "Made");
  };

  if (plans === null) return <Empty icon="route" title="Routes are not available" line="This server has no routes." />;
  return (
    <div className={"re-saved" + (plan ? "" : " re-saved-wide")}>
      {!list.length && !isLoading ? (
        <Empty icon="route" title="No saved routes yet" line={pageWords("routes").for} />
      ) : (
        <RouteListView
          plans={list}
          picked={plan?.id || ""}
          onPick={onPick}
          running={running.all}
          waiting={running.waiting}
          sessions={running.sessions}
          wide={!plan}
          onBlank={blank}
          onDescribe={() => setDescribing(true)}
          onDuplicate={duplicate}
          onImport={() => setImporting(true)}
        />
      )}
      {plan && (
        <div className="re-col">
          <RouteEditor plan={plan} plans={list} kinds={kinds} onDuplicate={duplicate} onClose={() => onPick("")} facts={<RouteFacts plan={plan} />} />
        </div>
      )}
      {importing && (
        <ImportRoutesDialog
          onCancel={() => setImporting(false)}
          onOpen={(id) => {
            setImporting(false);
            onPick(id);
          }}
        />
      )}
      {describing && (
        <DescribeRouteDialog
          kinds={kinds}
          onCancel={() => setDescribing(false)}
          onDrafted={(name, steps) => {
            setDescribing(false);
            void create({ ...blankPlan(), name, steps: insertSteps([], 0, steps) }, "Drafted");
          }}
        />
      )}
    </div>
  );
}
