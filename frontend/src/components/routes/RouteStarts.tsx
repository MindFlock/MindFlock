/** Routes › Saved, the editor's **Starts** row (SPEC §7.2, §7.6): what starts
 * a saved route by itself, said as ONE sentence that opens to edit in place:
 * "Starts by hand · Change", "Starts with each new ticket · Change" (a
 * built-in route: the sentence alone). Change opens the fields below; Done
 * folds them back. The "When … starts" dialog
 * (flights/TakeoffDialog) retired into it; its fields are here, drawn with
 * the ui/ controls and laid out as the editor's other settings (label left,
 * control right):
 *
 *   Starts       By hand · On a schedule · When something happens
 *   When this happens   (the third) a ticket, a PR, an issue, main moves,
 *                main is red, a hook fires: a Picker
 *   When         (a schedule) THE schedule editor (TemplateEditor's
 *                ScheduleWhen) with the server's preview of the next runs
 *   Watches      (main moves / is red) the repository
 *   Address      (a hook) the address to POST to, with Copy
 *   On           (a schedule, a watcher, a hook) "Starts by itself"; off is
 *                paused, nothing is deleted
 *   Repository · Agent   the session a start makes (a schedule, a watcher,
 *                a hook); for By hand they wait under More options
 *   More options Model; a schedule's Check first and spread; a watcher's
 *                quiet minutes
 *
 * Every change goes to the editor's `onChange`, which saves the route at once
 * (a typed field after a short pause). A built-in route is fixed: its Starts
 * reads as words. `focusStartsOf(id)` makes the next Starts drawn for that
 * route open, scroll into view and focus its segment (TakeoffDialog's door). */

import { useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "../../api/client";
import { Icon } from "../../icons";
import {
  EVENT_GROUP_HINT,
  EVENT_LABEL,
  EVENT_TRIGGERS,
  MAIN_TRIGGERS,
  TRIGGER_GROUPS,
  TRIGGER_HINT,
  kindOfGroup,
  scheduleOfWhen,
  triggerGroup,
  triggerMakesSession,
  triggerPausable,
  whenFormOf,
  type FlightPlan,
  type TriggerGroup,
  type TriggerKind,
  type WhenForm,
} from "../../lib/flights";
import type { TemplateRunsStatus } from "../../lib/templates";
import { PathField } from "../PathField";
import { useAgentChoices } from "../settings/screens/AgentPicker";
import { ScheduleExtrasBody, ScheduleWhen, extrasSet, extrasSummary } from "../dialogs/TemplateEditor";
import { useInstalledAgents } from "../flights/AgentPick";
import { HookUrlRow, useCronPreview, whenCron } from "../flights/TakeoffDialog";
import { AgentLogo } from "../ui/AgentLogo";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import { Picker, type PickerItem } from "../ui/Picker";
import { Segment } from "../ui/Segment";
import { Switch } from "../ui/Switch";
import { NOT_SCHEDULED, routeStarts } from "./RouteList";
import "./routeSide.css";

// ---- pure helpers (tested in __tests__/routeStarts.test.ts) -----------------

/** The Starts sentence: "Starts by hand", "Starts every day at 03:00",
 * "Starts on weekdays at 09:00", "Starts with each new ticket", "Starts
 * when main moves"; a schedule with no time is "Not scheduled yet"; a paused
 * trigger says "(paused)". */
export function startsSentence(plan: Pick<FlightPlan, "trigger">): string {
  const kind = plan.trigger?.kind || "manual";
  if (kind === "manual") return "Starts by hand";
  const w = routeStarts(plan);
  if (w === NOT_SCHEDULED) return NOT_SCHEDULED;
  if (/^Each /.test(w)) return "Starts with each " + w.slice(5);
  if (/^(Weekdays|Cron) /.test(w)) return "Starts on " + w.charAt(0).toLowerCase() + w.slice(1);
  return "Starts " + w.charAt(0).toLowerCase() + w.slice(1);
}

/** "By hand"'s line: nothing starts it by itself. */
export const BY_HAND_HINT = "Nothing starts it by itself: you pick it when you start work.";

/** The trigger a group means, keeping what the route already holds: an
 * event kind stays when "When something happens" is picked again, and a
 * schedule keeps its time. "On a schedule" picked fresh has NO time ("Not
 * scheduled yet") and starts switched off: the person picks a time and a
 * folder, then switches it on (judge 8 findings 2 and 3: one click saved
 * "Every day at 21:00", switched on, with no folder). */
export function triggerFor(plan: Pick<FlightPlan, "trigger">, group: TriggerGroup): FlightPlan["trigger"] {
  const kind = kindOfGroup(group, plan.trigger.kind);
  const fresh = kind === "schedule" && plan.trigger.kind !== "schedule";
  return {
    ...plan.trigger,
    kind,
    schedule: kind === "schedule" ? plan.trigger.schedule || null : null,
    ...(fresh ? { paused: true } : {}),
  };
}

/** The stops that need the folder to be a git repository: the ship ladder
 * and what reads a PR, a split's workers (each on a branch), and an agent or
 * a Verify that works on a branch of its own (not one in the folder itself). */
const GIT_KINDS = new Set(["ship", "checks", "reviews", "split", "join"]);
const BRANCH_KINDS = new Set(["agent", "verify"]);

/** Whether any stop of the route needs a git repository to work in. */
export function routeNeedsGit(plan: Pick<FlightPlan, "steps" | "session">): boolean {
  const inPlace = !!plan.session?.in_place;
  return (plan.steps || []).some((s) => GIT_KINDS.has(s.kind) || (!inPlace && BRANCH_KINDS.has(s.kind)));
}

/** What /api/repos/check says about the folder (null: not known yet). */
export type FolderCheck = { path: string; exists: boolean; is_dir: boolean; is_git: boolean } | null;

/** The folder's last name, for the line that names it ("home"). */
function folderName(path: string): string {
  const parts = path.replace(/[\\/]+$/, "").split(/[\\/]/);
  return parts[parts.length - 1] || path;
}

/** The line under Repository about the folder itself ("" = nothing to say):
 * not there, or not a git repository — "<name> is not a git repository: pick
 * a project folder" when a stop needs git, else what the route can't do
 * there. Said at once, as the folder is set (judge 8 finding 3). */
export function folderProblem(plan: Pick<FlightPlan, "steps" | "session">, check: FolderCheck): string {
  const path = plan.session.repo_path.trim();
  if (!path || !check || check.path !== path) return "";
  const name = folderName(path);
  if (!check.exists || !check.is_dir) return name + " isn't there: pick a project folder.";
  if (check.is_git) return "";
  if (routeNeedsGit(plan)) return name + " is not a git repository: pick a project folder.";
  return name + " is not a git repository: the route can run there, but it can't commit, push or work on a branch of its own.";
}

/** Why "Starts by itself" can't be switched on yet ("" = it can): a schedule
 * needs a saved time, a start that makes a session a folder, and that folder
 * must be one its stops can work in. */
export function startsBlocked(plan: Pick<FlightPlan, "trigger" | "steps" | "session">, check: FolderCheck): string {
  const kind = plan.trigger.kind;
  if (kind === "schedule" && !plan.trigger.schedule) return "Pick a time first.";
  if (!triggerMakesSession(kind) || kind === "manual") return "";
  if (!plan.session.repo_path.trim()) return "Pick a folder first.";
  const problem = folderProblem(plan, check);
  return problem && (!check?.exists || !check.is_dir || routeNeedsGit(plan)) ? "Pick a project folder first." : "";
}

/** The event kinds as the Picker lists them. */
export function eventItems(): PickerItem[] {
  return EVENT_TRIGGERS.map((k) => ({ id: k, label: EVENT_LABEL[k as keyof typeof EVENT_LABEL] }));
}

/** The agents as the Picker lists them: Default (the app's own) first, the
 * installed ones, the chosen one even when it is not installed; the rest
 * folded as "Not installed". With nothing known about what is installed,
 * every agent is offered. */
export function agentItems(names: readonly string[], installed: Record<string, boolean> | null, fallback: string, value: string): { items: PickerItem[]; rest: PickerItem[] } {
  const item = (n: string): PickerItem => ({ id: n, label: n, logo: <AgentLogo agent={n} size={16} decorative /> });
  const usable = installed ? names.filter((n) => installed[n] === true || n === value) : names.slice();
  if (value && !usable.includes(value)) usable.push(value);
  const items: PickerItem[] = [{ id: "", label: fallback ? "Default · " + fallback : "Default", detail: "Settings › Agents" }, ...usable.map(item)];
  const rest = installed ? names.filter((n) => !usable.includes(n)).map(item) : [];
  return { items, rest };
}

/** What a closed More options says is set ("model opus, check first"). */
export function moreOptionsOn(plan: Pick<FlightPlan, "trigger" | "session">, when: Pick<WhenForm, "days" | "precheck" | "spread">): string {
  const kind = plan.trigger.kind;
  const quiet = plan.trigger.quiet_minutes ?? 60;
  return [
    plan.session.model ? "model " + plan.session.model : "",
    kind === "schedule" ? extrasSummary(when) : "",
    (MAIN_TRIGGERS.includes(kind) || kind === "hook") && quiet !== 60 ? quiet + " min quiet" : "",
    kind === "manual" && plan.session.repo_path.trim() ? "repository set" : "",
    kind === "manual" && plan.session.program ? plan.session.program : "",
  ]
    .filter(Boolean)
    .join(", ");
}

/** The route with every session field there (an older or partial record
 * may leave some out), so the rows read and write whole values. */
export function withSession(plan: FlightPlan): FlightPlan {
  return { ...plan, session: { repo_path: "", program: "", model: "", in_place: false, ...(plan.session as Partial<FlightPlan["session"]> | undefined) } };
}

/** /api/repos/check for the route's folder, asked a moment after it stops
 * changing (null until it answers, and for no folder). */
function useFolderCheck(path: string): FolderCheck {
  const [check, setCheck] = useState<FolderCheck>(null);
  useEffect(() => {
    const p = path.trim();
    if (!p) {
      setCheck(null);
      return;
    }
    let live = true;
    const t = setTimeout(() => {
      api<Omit<NonNullable<FolderCheck>, "path">>("/api/repos/check?path=" + encodeURIComponent(p))
        .then((c) => live && setCheck({ path: p, exists: !!c.exists, is_dir: !!c.is_dir, is_git: !!c.is_git }))
        .catch(() => live && setCheck(null));
    }, 400);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [path]);
  return check;
}

// ---- the door from the retired dialog ----------------------------------------

let focusNext = "";

/** The next Starts drawn for route `id` scrolls into view, its segment
 * focused (the "What starts it…" doors that opened the dialog). */
export function focusStartsOf(id: string): void {
  focusNext = id;
}

// ---- the row ----------------------------------------------------------------------

type Change = (p: Partial<FlightPlan>, delay?: number) => void;

function StartsRow({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <div className="re-set rs-set" role="group" aria-label={label}>
      <span className="re-set-label">{label}</span>
      <div className="rs-ctl">
        {children}
        {hint && <p className="rs-hint">{hint}</p>}
      </div>
    </div>
  );
}

export type RouteStartsProps = {
  plan: FlightPlan;
  /** A built-in route: read-only words. */
  fixed?: boolean;
  onChange: Change;
  /** The fields open at first (tests); else shut, or open for focusStartsOf. */
  initialOpen?: boolean;
};

export function RouteStarts({ plan, fixed, onChange, initialOpen }: RouteStartsProps) {
  const host = useRef<HTMLElement>(null);
  const [open, setOpen] = useState(() => !!initialOpen || (!fixed && focusNext === plan.id));
  useEffect(() => {
    if (focusNext !== plan.id || !host.current) return;
    focusNext = "";
    host.current.scrollIntoView?.({ block: "nearest" });
    host.current.querySelector<HTMLElement>('.rs-fields [role="radio"][aria-checked="true"], .rs-fields button, button')?.focus();
  }, [plan.id]);
  return (
    <section className="rs-starts" aria-label="What starts it" ref={host}>
      <p className="rs-sentence">
        <span className="rs-says">{startsSentence(plan)}</span>
        {!fixed && (
          <Button size="sm" variant="quiet" className="rs-change" aria-expanded={open} aria-label={open ? "Done changing what starts it" : "Change what starts it"} onClick={() => setOpen((o) => !o)}>
            {open ? "Done" : "Change"}
          </Button>
        )}
      </p>
      {open && !fixed && (
        <div className="rs-fields">
          <StartsFields plan={withSession(plan)} onChange={onChange} />
        </div>
      )}
    </section>
  );
}

function StartsFields({ plan, onChange }: { plan: FlightPlan; onChange: Change }) {
  const agents = useAgentChoices();
  const installed = useInstalledAgents();
  // The schedule's fields are the form's own (seeded once per route): a
  // half-typed cron or a cleared time is not a schedule yet, and re-deriving
  // the fields from what it saves would flip the mode back.
  const [when, setWhen] = useState<WhenForm>(() => whenFormOf(plan.trigger.schedule));
  const kind = plan.trigger.kind;
  const group = triggerGroup(kind);
  const preview = useCronPreview(kind === "schedule" ? whenCron(when) : "");
  const runs = (plan as FlightPlan & { runs?: { tz?: string } & Partial<Pick<TemplateRunsStatus, "runs_here" | "runs_on">> }).runs;
  const watchesMain = MAIN_TRIGGERS.includes(kind);
  const isHook = kind === "hook";
  const sessionRows = triggerMakesSession(kind) && kind !== "manual";
  const quiet = plan.trigger.quiet_minutes ?? 60;
  const [more, setMore] = useState(() => !!plan.session.model || (kind === "schedule" && extrasSet(when)) || ((watchesMain || isHook) && quiet !== 60));
  const moreOn = moreOptionsOn(plan, when);
  const check = useFolderCheck(sessionRows ? plan.session.repo_path : "");
  const problem = sessionRows ? folderProblem(plan, check) : "";
  const blocked = startsBlocked(plan, check);
  // A schedule with no time saved: "Not scheduled yet" and Pick a time; the
  // editor opens on that button (or once a time is being typed).
  const unscheduled = kind === "schedule" && !plan.trigger.schedule;
  const [picking, setPicking] = useState(false);
  // On only when it really starts by itself: never a schedule with no time.
  const on = !plan.trigger.paused && !(kind === "schedule" && !plan.trigger.schedule);

  const setTrigger = (patch: Partial<FlightPlan["trigger"]>, delay = 0) => onChange({ trigger: { ...plan.trigger, ...patch } }, delay);
  const setSession = (patch: Partial<FlightPlan["session"]>, delay = 0) => onChange({ session: { ...plan.session, ...patch } }, delay);
  const setWhenForm = (patch: Partial<WhenForm>) => {
    const w = { ...when, ...patch };
    setWhen(w);
    // A typed time or cron waits a moment; a picked day saves at once.
    setTrigger({ schedule: scheduleOfWhen(w) }, "at" in patch || "cron" in patch || "date" in patch || "precheck" in patch ? 600 : 0);
  };
  const agentList = agentItems(agents.names, installed, agents.fallback, plan.session.program);
  const repoRow = (
    <StartsRow label="Repository" hint={!plan.session.repo_path.trim() && kind !== "manual" ? "Needed: without a folder it can't start by itself." : problem || undefined}>
      <PathField
        id={"rs-repo-" + plan.id}
        className="fl-path rs-path"
        value={plan.session.repo_path}
        placeholder={kind === "manual" ? "Ask when it starts" : "The repository its session works in"}
        pickerTitle="The repository this route's sessions start in"
        onChange={(v) => setSession({ repo_path: v }, 600)}
      />
    </StartsRow>
  );
  const agentRow = (
    <StartsRow label="Agent">
      <Picker
        label="Agent"
        className="rs-agent"
        items={agentList.items}
        unusable={agentList.rest.length ? { label: "Not installed", items: agentList.rest } : undefined}
        value={plan.session.program || ""}
        searchPlaceholder="Find an agent…"
        onChange={(program) => setSession({ program })}
      />
    </StartsRow>
  );

  return (
    <>
      <StartsRow label="Starts">
        <Segment
          label="Starts"
          options={TRIGGER_GROUPS.map((g) => ({ value: g.v, label: g.label }))}
          value={group}
          onChange={(g) => onChange({ trigger: triggerFor(plan, g) })}
        />
        {group === "manual" && <p className="rs-hint">{BY_HAND_HINT}</p>}
        {/* Under By hand only: under "On a schedule" the events read as the
            schedule's own (judge 8, words read twice). */}
        {group === "manual" && <p className="rs-hint rs-event-hint">{EVENT_GROUP_HINT}</p>}
      </StartsRow>
      {group === "event" && (
        <StartsRow label="When this happens" hint={isHook ? undefined : TRIGGER_HINT[kind]}>
          <Picker label="When this happens" className="rs-event" items={eventItems()} value={kind} onChange={(k) => onChange({ trigger: triggerFor({ trigger: { ...plan.trigger, kind: k as TriggerKind } }, "event") })} />
        </StartsRow>
      )}
      {unscheduled && !picking && (
        <StartsRow label="When">
          <span className="rs-unscheduled">
            <span className="re-set-value">{NOT_SCHEDULED}</span>
            <Button size="sm" className="rs-pick-time" onClick={() => setPicking(true)}>
              Pick a time
            </Button>
          </span>
        </StartsRow>
      )}
      {kind === "schedule" && (!unscheduled || picking) && (
        <StartsRow label="When" hint={unscheduled ? NOT_SCHEDULED + ": nothing starts it until a time is saved." : undefined}>
          <div className="tpl-editor tpl-sched-editor fl-schedule-when rs-when">
            <ScheduleWhen
              form={when}
              cronPreview={preview}
              tz={runs?.tz || ""}
              runs={runs && typeof runs.runs_here === "boolean" ? { runs_here: runs.runs_here, runs_on: runs.runs_on || "" } : undefined}
              extras={false}
              focusTime={picking}
              onForm={setWhenForm}
            />
          </div>
        </StartsRow>
      )}
      {watchesMain && (
        <StartsRow label="Watches">
          <PathField
            id={"rs-watch-" + plan.id}
            className="fl-path rs-path"
            value={plan.trigger.repo || ""}
            placeholder="An absolute path to a git repository"
            pickerTitle="The repository whose main branch this watches"
            onChange={(v) => setTrigger({ repo: v }, 600)}
          />
        </StartsRow>
      )}
      {isHook && (
        <StartsRow label="Address" hint={TRIGGER_HINT.hook}>
          <HookUrlRow plan={plan} />
        </StartsRow>
      )}
      {triggerPausable(kind) && (
        <StartsRow
          label="On"
          hint={
            !on && blocked
              ? blocked + " Then switch it on."
              : plan.trigger.paused
                ? "Paused: nothing is deleted, it just won't start until you switch this back on."
                : undefined
          }
        >
          <span className="rs-on">
            <Switch label="Starts by itself" checked={on} disabled={!on && !!blocked} onChange={(v) => setTrigger({ paused: !v })} />
            <span className="re-set-value">Starts by itself</span>
          </span>
        </StartsRow>
      )}
      {sessionRows && repoRow}
      {sessionRows && agentRow}
      <button type="button" className="re-more-toggle rs-more-toggle" aria-expanded={more} onClick={() => setMore((m) => !m)}>
        <Icon name={more ? "chev-d" : "chev-r"} size={12} />
        <span>
          More options{!more && moreOn && <span className="re-more-hint">{": " + moreOn}</span>}
        </span>
      </button>
      {more && (
        <div className="re-more rs-more">
          {kind === "manual" && repoRow}
          {kind === "manual" && agentRow}
          <StartsRow label="Model">
            <Field label="Model" className="rs-model" value={plan.session.model} placeholder="The agent's default" onChange={(model) => setSession({ model }, 600)} />
          </StartsRow>
          {kind === "schedule" && (
            <StartsRow label="Before it runs">
              <div className="tpl-editor tpl-sched-editor fl-extras rs-extras">
                <ScheduleExtrasBody form={when} onForm={setWhenForm} />
              </div>
            </StartsRow>
          )}
          {(watchesMain || isHook) && (
            <StartsRow label="Quiet" hint="No second start inside this many minutes.">
              <Field
                label="Quiet minutes"
                className="rs-quiet"
                type="number"
                min={0}
                inputMode="numeric"
                value={String(quiet)}
                end="min"
                onChange={(v) => setTrigger({ quiet_minutes: v === "" ? 0 : Math.max(0, Math.round(Number(v) || 0)) }, 600)}
              />
            </StartsRow>
          )}
        </div>
      )}
    </>
  );
}
