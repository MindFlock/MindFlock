/** `<WorkBox>`: the work box (SPEC §8.2). A text box that, as you type a
 * task, offers the same four destinations, in the same order and words,
 * wherever a task is typed (the top box, New's split ▾, the phone's "+"
 * sheet):
 *
 *   1  Send to <session>     the session already on it, and why it matched
 *                            ("Matched on its task's words" / "Picked by a
 *                            small model" / "You named it"); "Wrong one?"
 *                            lists the other sessions
 *   2  Start a new session   its chips: agent · project · route · computer
 *   3  Save as an idea       the live Ideas rule ("Kept in Your list until
 *                            you start it" / "Starts by itself when Claude is
 *                            under 50%"); several lines: "Add as 3 ideas?"
 *   4  Schedule it…          the schedule fields, inline
 *
 * Tab cycles the destinations (Shift+Tab back), Enter does the selected one,
 * Shift+Enter is a new line. Which one starts selected is the server's
 * `preselect` (POST /api/work/destinations): Send when a session matches with
 * confidence in the top box, else Start; never Send while "Always ask before
 * sending" is on. A session stopped at its account limit asks first: "flaky-ci
 * waits until 3:40 pm — send anyway? It runs then."
 *
 * Three layers, so a place with its own input (the top box) draws the same
 * rows: the pure helpers (`destRows`, `limitQuestion`, …), `WorkBoxView`
 * (the rows, drawn from props), and `useWorkBox` (the fetch, the keys and the
 * actions). `WorkBox` is the three together with its own text box:
 *
 *   <WorkBox place="top" onDone={close} />
 *
 * The actions go through the endpoints that already do them: POST
 * /api/router/send (a session, or a new one), POST /api/flights/start (the
 * new session's route), POST /api/ideas, POST /api/templates (a schedule).
 *
 * A schedule runs in a folder: the server's `schedule.repo` (the project the
 * task names, else the project you are in, else your only project). With
 * none, "Schedule it…" asks for the folder on the spot ("Which folder should
 * it run in?", the projects MindFlock knows, Other folder…) and sends
 * nothing until one is picked (newcomer judge N3). Clicking the selected row
 * does what Enter does; an error goes away when the text changes.
 *
 * A click on a row or on a button among the rows leaves the keyboard in the
 * box (`keepTyping`), so Enter still does the selected row; the schedule
 * fields end in a **Schedule** button, and Enter in the time or date field
 * schedules too (newcomer judge 4, finding 3). */
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { Icon, type IconName } from "../../icons";
import { api, ApiError } from "../../api/client";
import { toast } from "../../lib/toast";
import { sendLater } from "../omnibox/placer";
import { agentName } from "../../lib/agentNames";
import type { FlightPlan, StepKindDef } from "../../lib/flights";
import { useFlightKinds, useFlightPlans } from "../../state/queries";
import { AgentLogo } from "../ui/AgentLogo";
import { Button } from "../ui/Button";
import { Chip } from "../ui/Chip";
import { Field } from "../ui/Field";
import { Kbd } from "../ui/Kbd";
import { onMac, platformKeys } from "../../lib/platform";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { Segment } from "../ui/Segment";
import { JUST_THE_AGENT, JUST_THE_AGENT_LABEL, RoutePickerView } from "../routes/RoutePicker";
import { openFolderPicker } from "../../lib/folderPicker";
import { defaultSchedule, scheduleBody, scheduleFromText, scheduledLine, scheduleProblem, scheduleWords, weeklyLabel, withDays, type ScheduleDays, type ScheduleFields } from "./quickSchedule";
import { scheduledActions } from "./scheduledToast";
import "./workBox.css";

// --------------------------------------------------------------------------- //
// The server's answer
// --------------------------------------------------------------------------- //
export type WorkSession = {
  title: string;
  /** The agent's id, for its logo ("claude", "codex"). */
  agent: string;
  activity?: string;
  /** Epoch seconds a session stopped at its account limit runs again; 0 = not. */
  limited_until?: number;
};

export type WorkMatch = WorkSession & {
  how: "name" | "model" | "words" | string;
  /** "Matched on its task's words" / "Picked by a small model" / "You named it". */
  why: string;
  confidence: "high" | "low" | string;
};

export type WorkDestinations = {
  /** What is sent to a session: the task with its addressing taken off. */
  text: string;
  /** Non-empty lines in the box. */
  lines: number;
  match: WorkMatch | null;
  /** "Wrong one?": the other sessions, the router's next choices first. */
  others: WorkSession[];
  preselect: "send" | "new";
  ask_first: boolean;
  idea: { auto: boolean; rule: string };
  /** The agent a new session starts with. */
  agent?: string;
  /** Where a new session would start (no sure match). */
  repo?: { kind?: string; path?: string; name?: string; why?: string } | null;
  /** Where "Schedule it…" runs: `repo` null means ask, from `folders`. */
  schedule?: { repo: (WorkFolder & { why?: string }) | null; folders: WorkFolder[] };
};

/** A folder a schedule can run in. */
export type WorkFolder = { path: string; name: string };

/** "/Users/me/acme-web/" → "acme-web". */
export function folderName(path: string): string {
  const parts = String(path || "")
    .replace(/[\\/]+$/, "")
    .split(/[\\/]/);
  return parts[parts.length - 1] || path;
}

/** The server's refusal without its own "can't schedule it:" lead, so the
 * box never says it twice. */
export function scheduleRefusal(message: string): string {
  return "Couldn't schedule it: " + String(message || "").replace(/^can't schedule it:\s*/i, "");
}

/** Where the box is: the server pre-selects for "top" and "new"; the phone's
 * "+" sheet behaves as the top box. */
export type WorkPlace = "top" | "new" | "phone";

/** The schedule fields' own button (SPEC §8.2: Schedule it… opens the
 * fields; this does it). */
export const SCHEDULE_BUTTON = "Schedule";

export type DestId = "send" | "new" | "idea" | "schedule";
export const DEST_ORDER: readonly DestId[] = ["send", "new", "idea", "schedule"];

// --------------------------------------------------------------------------- //
// Pure helpers
// --------------------------------------------------------------------------- //
// The quick schedule's fields and words are work/quickSchedule's, shared
// with New (and so with Incoming's "+ Schedule a task").
export { defaultSchedule, scheduleWords, type ScheduleDays, type ScheduleFields } from "./quickSchedule";

/** "3:40 pm": a time of day, the way the box says when a limit ends. */
export function clockWords(epochMs: number): string {
  const d = new Date(epochMs);
  const h = d.getHours();
  const m = String(d.getMinutes()).padStart(2, "0");
  return (h % 12 || 12) + ":" + m + (h < 12 ? " am" : " pm");
}

/** What the box asks before sending to a session stopped at its account
 * limit; null when it is not. */
export function limitQuestion(s: WorkSession | null | undefined, nowMs: number = Date.now()): string | null {
  if (!s) return null;
  const until = (s.limited_until || 0) * 1000;
  if (until > nowMs) return `${s.title} waits until ${clockWords(until)} — send anyway? It runs then.`;
  if (s.activity === "limit") return `${s.title} is at its usage limit — send anyway? It runs when the limit resets.`;
  return null;
}

/** The non-empty lines, each an idea of its own. */
export function taskLines(text: string): string[] {
  return text
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);
}

/** A schedule's name: the task's first words, short enough for a row. */
export function scheduleName(text: string): string {
  const first = taskLines(text)[0] || "Scheduled task";
  return first.length > 60 ? first.slice(0, 59).trimEnd() + "…" : first;
}

export type DestRow = {
  id: DestId;
  icon: IconName;
  label: string;
  detail: string;
  /** The session a Send goes to (row 1 only). */
  session?: WorkSession | null;
};

/** Where the top box's Enter sends the words (the server's own place,
 * POST /api/dispatch/preview), so these rows never say otherwise: one
 * decision, one source. `session`: the session Enter answers or sends to;
 * `choices`: the sessions it asks between; `repo`: the project a new
 * session or schedule runs in, null when it asks which project. */
export type WorkLead = {
  session?: string;
  why?: string;
  choices?: string[];
  repo?: WorkFolder | null;
};

/** The words under "Start a new session" when it asks which project. */
export const PICK_PROJECT = "you pick the project";

export type DestRowOpts = {
  /** The session picked under "Wrong one?", over the server's match. */
  picked?: WorkSession | null;
  /** Where Enter sends it, over the work box's own guess. */
  lead?: WorkLead;
  /** The new session's route name ("Ship it"; Just the agent by default). */
  routeName?: string;
  schedule?: ScheduleFields;
  /** The folder the schedule runs in, by name ("" not known yet). */
  scheduleIn?: string;
  /** The text in the box (its lines decide "Add as N ideas?"). */
  text?: string;
};

/** The four rows, in their fixed order, with their words. */
export function destRows(data: WorkDestinations | null, opts: DestRowOpts = {}): DestRow[] {
  const lead = opts.lead;
  const asks = !opts.picked && !lead?.session && !!lead?.choices?.length;
  // Enter holds it with no session to pick: no session here either.
  const none = !opts.picked && !lead?.session && lead?.choices?.length === 0;
  const session: WorkSession | null = opts.picked ?? (lead?.session ? leadSession(data, lead.session) : asks || none ? null : data?.match ?? null);
  const why = opts.picked ? "You picked it" : lead?.session ? lead.why || "Where Enter sends it" : data?.match?.why || "";
  const lines = opts.text !== undefined ? taskLines(opts.text).length : data?.lines ?? 0;
  const agent = data?.agent ? agentName(data.agent) : "";
  const repo = newRepo(data, lead);
  const where = repo ? " in " + repo.name : lead?.repo === null ? " · " + PICK_PROJECT : "";
  const newDetail = [(agent || "The default agent") + where, opts.routeName || JUST_THE_AGENT_LABEL, "this computer"].join(" · ");
  return [
    {
      id: "send",
      icon: "send",
      label: session ? "Send to " + session.title : "Send to a session",
      // The button beside it says "Pick one" (judge 9, finding 6: "Wrong
      // one?" beside a line that says nothing matched).
      detail: session
        ? why
        : asks
          ? "Which one? " + lead!.choices!.join(" or ")
          : data && (data.others.length || data.match)
            ? "No session matches these words"
            : "No session is running",
      session,
    },
    { id: "new", icon: "plus", label: "Start a new session", detail: newDetail },
    {
      id: "idea",
      icon: "idea",
      label: lines > 1 ? `Add as ${lines} ideas?` : "Save as an idea",
      detail: data?.idea.rule || "Kept in Your list until you start it",
    },
    {
      id: "schedule",
      icon: "schedule",
      label: "Schedule it…",
      detail: scheduleWords(opts.schedule ?? defaultSchedule()) + (opts.scheduleIn ? " · in " + opts.scheduleIn : ""),
    },
  ];
}

/** The session `title` as the box draws it: the server's own row when it
 * listed it, else just its name. */
function leadSession(data: WorkDestinations | null, title: string): WorkSession {
  const known = [data?.match, ...(data?.others || [])].find((s) => s && s.title === title);
  return known ? { title: known.title, agent: known.agent, activity: known.activity, limited_until: known.limited_until } : { title, agent: "", activity: "", limited_until: 0 };
}

/** Where a new session starts: Enter's project when it named one, none
 * when Enter asks which, else the work box's own guess. */
export function newRepo(data: WorkDestinations | null, lead?: WorkLead): WorkFolder | null {
  if (lead && lead.repo !== undefined) return lead.repo;
  return data?.repo?.path ? { path: data.repo.path, name: data.repo.name || folderName(data.repo.path) } : null;
}

/** The row Enter does when the answer arrives. */
export function preselectIndex(data: WorkDestinations | null): number {
  if (!data) return 1;
  return data.preselect === "send" && data.match && !data.ask_first ? 0 : 1;
}

/** Tab / Shift+Tab: the next row, wrapping. */
export function cycleDest(i: number, dir: 1 | -1, n: number = DEST_ORDER.length): number {
  return (((i + dir) % n) + n) % n;
}

/** Shift+Enter is a new line; Enter does; Tab cycles (only while there is a
 * task, so an empty box lets Tab leave it). */
export function workKey(e: { key: string; shiftKey: boolean; altKey?: boolean; ctrlKey?: boolean; metaKey?: boolean; isComposing?: boolean }, hasText: boolean): "next" | "prev" | "do" | null {
  if (e.isComposing || e.altKey || e.ctrlKey || e.metaKey) return null;
  if (e.key === "Tab" && hasText) return e.shiftKey ? "prev" : "next";
  if (e.key === "Enter" && !e.shiftKey && hasText) return "do";
  return null;
}

// --------------------------------------------------------------------------- //
// The view
// --------------------------------------------------------------------------- //
export type WorkBoxViewProps = {
  rows: DestRow[];
  selected: number;
  onSelect(i: number): void;
  onDo(i: number): void;
  /** "Wrong one?": the sessions to pick from. */
  others: WorkSession[];
  onPick(s: WorkSession): void;
  /** The new session's agent, for its chip. */
  agent?: string;
  /** The new session's project, for its chip. */
  project?: string;
  route: string;
  onRoute(id: string): void;
  plans?: readonly FlightPlan[] | null;
  kinds?: readonly StepKindDef[] | null;
  schedule: ScheduleFields;
  onSchedule(s: ScheduleFields): void;
  /** The folder the schedule runs in (null: not known, ask). */
  scheduleFolder?: WorkFolder | null;
  /** The projects to pick from when asking. */
  folders?: WorkFolder[];
  /** Enter was pressed with no folder: the question is the thing to answer. */
  askFolder?: boolean;
  onFolder?(f: WorkFolder): void;
  /** Other folder…: the folder picker window. */
  onOtherFolder?(anchor: HTMLElement | null): void;
  /** A question to answer before the selected row goes (a limit, low memory). */
  confirm?: { text: string; yes: string } | null;
  onConfirm?(): void;
  onCancel?(): void;
  busy?: boolean;
  error?: string;
  /** The box itself, drawn above the rows (left out by a place with its own). */
  box?: ReactNode;
  id?: string;
  /** The key hints under the rows; a place with its own footer (the top
   * box) leaves them out. Default on. */
  foot?: boolean;
  /** A destination left out (its index kept): the top box drops "Start a
   * new session" while its Send it already starts one (judge 9, finding 6). */
  hide?: string;
};

/** "Wrong one?" beside a matched session; "Pick one" when none matched. */
export function WrongOne({ others, onPick, label = "Wrong one?" }: { others: WorkSession[]; onPick(s: WorkSession): void; label?: string }) {
  const m = useMenuTrigger<HTMLButtonElement>();
  const entries: MenuEntry[] = others.length
    ? others.map((s) => ({ id: s.title, label: s.title, detail: agentName(s.agent), onSelect: () => onPick(s) }))
    : [{ label: "No other session", disabled: "none is running" }];
  return (
    <>
      <button type="button" className="wb-wrong" {...m.triggerProps}>
        {label}
        <Icon name="chev-d" size={12} />
      </button>
      {m.open && <Menu {...m.menuProps} label="Send to another session" entries={entries} />}
    </>
  );
}

/** A press on the rows or their buttons keeps the focus where it is (the
 * box being typed in), so Enter goes on doing the selected row after a
 * click. Fields the person types into (the time, the date) still take it. */
export function keepTyping(e: { target: EventTarget | null; preventDefault(): void }): void {
  const t = e.target as Element | null;
  if (t?.closest?.("input, textarea, select, [contenteditable='true']")) return;
  e.preventDefault();
}

/** Enter in the schedule's own fields (the time, the date) schedules, as
 * Enter in the box does. */
export function scheduleFieldKey(e: { key: string; shiftKey?: boolean; altKey?: boolean; ctrlKey?: boolean; metaKey?: boolean; target: EventTarget | null; preventDefault(): void }, schedule: () => void): void {
  if (e.key !== "Enter" || e.shiftKey || e.altKey || e.ctrlKey || e.metaKey) return;
  if ((e.target as Element | null)?.tagName !== "INPUT") return;
  e.preventDefault();
  schedule();
}

/** The grid row each destination sits on, and the row its extras (the new
 * session's chips, the schedule fields) open on under the selected one. A
 * hidden one (`skip`) takes no row. */
export function destGridRows(n: number, selected: number, extras: boolean, skip = -1): { rows: number[]; extra: number } {
  const rows: number[] = [];
  let r = 1;
  let extra = 0;
  for (let i = 0; i < n; i++) {
    if (i === skip) {
      rows.push(0);
      continue;
    }
    rows.push(r++);
    if (i === selected && extras) extra = r++;
  }
  return { rows, extra };
}

export function WorkBoxView(props: WorkBoxViewProps) {
  const { rows, selected, onSelect, onDo, confirm } = props;
  const listId = (props.id || "wb") + "-dests";
  const sel = rows[selected];
  const extras = !!sel && (sel.id === "new" || sel.id === "schedule");
  const hideAt = props.hide ? rows.findIndex((r) => r.id === props.hide) : -1;
  const grid = destGridRows(rows.length, selected, extras, hideAt);
  const sendAt = rows.findIndex((r) => r.id === "send");
  const send = rows[sendAt];
  // Left out (the top box's Enter row names the session and wears it).
  const wrong = !!send && sendAt !== hideAt && (!!send.session || props.others.length > 0);
  // The listbox holds only its four options; "Wrong one?" and the selected
  // row's chips or fields are siblings laid on the same grid (the listbox is
  // `display: contents`), so no control sits inside an option.
  return (
    <div className="wb">
      {props.box}
      <div className="wb-label" id={listId + "-label"}>
        Where should your task go?
      </div>
      <div className="wb-grid" onMouseDown={keepTyping}>
        <div className="wb-dests" role="listbox" id={listId} aria-labelledby={listId + "-label"} aria-activedescendant={sel ? listId + "-" + sel.id : undefined}>
          {rows.map((r, i) => {
            if (i === hideAt) return null;
            const on = i === selected;
            return (
              <div
                key={r.id}
                id={listId + "-" + r.id}
                role="option"
                aria-selected={on}
                className={"wb-dest" + (on ? " is-on" : "") + (on && extras ? " has-more" : "") + (i === sendAt && wrong ? " has-wrong" : "")}
                style={{ gridRow: grid.rows[i] }}
                // The selected row does on a click what Enter does.
                onClick={() => (on ? onDo(i) : onSelect(i))}
              >
                <span className="wb-ic">{r.id === "send" && r.session ? <AgentLogo agent={r.session.agent} size={14} decorative /> : <Icon name={r.icon} size={14} />}</span>
                <span className="wb-l">{r.label}</span>
                <span className="wb-k">{on ? <Kbd>Enter</Kbd> : null}</span>
                <span className="wb-d">{r.detail}</span>
              </div>
            );
          })}
        </div>
        {wrong ? (
          <span className="wb-wrong-at" style={{ gridRow: grid.rows[sendAt] }}>
            <WrongOne others={props.others} onPick={props.onPick} label={send.session ? "Wrong one?" : "Pick one"} />
          </span>
        ) : null}
        {extras && sel.id === "new" ? (
          <div className="wb-more is-on" style={{ gridRow: grid.extra }}>
            <div className="wb-chips">
              <Chip lead={props.agent ? <AgentLogo agent={props.agent} size={14} decorative /> : undefined}>{props.agent ? agentName(props.agent) : "The default agent"}</Chip>
              <Chip icon="branch">{props.project || "Picked from the task"}</Chip>
              <Chip icon="device">this computer</Chip>
            </div>
            <RoutePickerView value={props.route} onChange={props.onRoute} plans={props.plans} kinds={props.kinds} />
          </div>
        ) : null}
        {extras && sel.id === "schedule" ? (
          <div className="wb-more wb-sched is-on" style={{ gridRow: grid.extra }} onKeyDown={(e) => scheduleFieldKey(e, () => onDo(selected))}>
            <ScheduleWhen value={props.schedule} onChange={props.onSchedule} className="wb" />
            <ScheduleFolder {...props} />
            <span className="wb-sched-go">
              <Button size="sm" variant="primary" icon="schedule" disabled={props.busy} onClick={() => onDo(selected)}>
                {SCHEDULE_BUTTON}
              </Button>
            </span>
          </div>
        ) : null}
      </div>
      {confirm ? (
        <div className="wb-confirm" role="alertdialog" aria-label={confirm.text}>
          <span>{confirm.text}</span>
          <span className="wb-grow" />
          <Button size="sm" variant="quiet" onClick={props.onCancel}>
            Cancel
          </Button>
          <Button size="sm" variant="primary" onClick={props.onConfirm} autoFocus>
            {confirm.yes}
          </Button>
        </div>
      ) : null}
      {props.error ? (
        <div className="wb-error" role="alert">
          {props.error}
        </div>
      ) : null}
      {props.foot === false ? null : <div className="wb-foot">{props.busy ? "Working on it…" : platformKeys("Tab destinations · Enter does it · Shift+Enter new line", onMac())}</div>}
    </div>
  );
}

/** How often (Once · Every weekday · Every day, and "Every Friday" when the
 * task said so), the day for Once, and the time: the same fields in the top
 * box and in New. The time box draws the person's own clock, and so does
 * every word about the schedule (quickSchedule.clockOf). */
export function ScheduleWhen({ value, onChange, className }: { value: ScheduleFields; onChange(s: ScheduleFields): void; className: string }) {
  const options: { value: ScheduleDays; label: string }[] = [
    { value: "once", label: "Once" },
    { value: "weekdays", label: "Every weekday" },
    { value: "daily", label: "Every day" },
  ];
  if (value.days === "weekly") options.push({ value: "weekly", label: weeklyLabel(value.weekday) });
  return (
    <>
      <Segment label="How often" value={value.days} onChange={(days) => onChange(withDays(value, days))} options={options} />
      {value.days === "once" ? <Field type="date" label="On" className={className + "-date"} value={value.date || ""} onChange={(date) => onChange({ ...value, date })} /> : null}
      <Field type="time" label="At" className={className + "-time"} value={value.at} onChange={(at) => onChange({ ...value, at })} />
    </>
  );
}

/** Where the schedule runs: "Runs in acme-web", or, when no project is
 * clear, "Which folder should it run in?" with the projects and Other
 * folder…. */
function ScheduleFolder(props: WorkBoxViewProps) {
  const sel = props.scheduleFolder || null;
  const folders = props.folders || [];
  const list = sel && !folders.some((f) => f.path === sel.path) ? [sel, ...folders] : folders;
  return (
    <div className={"wb-sched-in" + (props.askFolder && !sel ? " is-asking" : "")} role="group" aria-label="Where it runs">
      <span className="wb-sched-q">{sel ? "Runs in" : "Which folder should it run in?"}</span>
      {list.map((f) => (
        <Button
          key={f.path}
          size="sm"
          // The picked folder is pressed, not primary: the Schedule button
          // is the one primary thing while the schedule is open.
          variant="secondary"
          icon={sel?.path === f.path ? "check" : undefined}
          className={sel?.path === f.path ? "is-on" : undefined}
          aria-pressed={sel?.path === f.path}
          title={f.path}
          onClick={() => props.onFolder?.(f)}
        >
          {f.name}
        </Button>
      ))}
      <Button size="sm" variant="quiet" onClick={(e) => props.onOtherFolder?.(e.currentTarget as HTMLElement)}>
        {list.length ? "Other folder…" : "Choose a folder…"}
      </Button>
    </div>
  );
}

// --------------------------------------------------------------------------- //
// The hook: fetch, keys, actions
// --------------------------------------------------------------------------- //
export type WorkDone = { dest: DestId; title?: string; ideas?: number };

export type UseWorkBoxOpts = {
  text: string;
  place?: WorkPlace;
  /** After a destination did its job (close the box, clear the text). */
  onDone?(done: WorkDone): void;
  /** Milliseconds to wait for typing to settle before asking the server. */
  debounceMs?: number;
  /** The session in focus: new work and schedules run in its project
   * unless the task names another (POST /api/work/destinations `here`). */
  here?: string | null;
  /** Send's toast Undo was pressed in its 4 s: nothing reached the session;
   * `text` is what was typed (the top box puts it back, to send elsewhere). */
  onUndo?(text: string): void;
  /** Where Enter sends it (the top box): the rows say the same. */
  lead?: WorkLead;
};

function errText(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

type Confirm = { text: string; yes: string; go(): void };

export function useWorkBox({ text, place = "top", onDone, debounceMs = 250, onUndo, here, lead }: UseWorkBoxOpts) {
  const [data, setData] = useState<WorkDestinations | null>(null);
  const [selected, setSelected] = useState(1);
  const [picked, setPicked] = useState<WorkSession | null>(null);
  const [route, setRoute] = useState<string>(JUST_THE_AGENT);
  const [schedule, setScheduleNow] = useState<ScheduleFields>(() => defaultSchedule());
  // The fields follow the task's words ("tonight", "every Friday at 8")
  // until the person sets them by hand.
  const schedTouched = useRef(false);
  const setSchedule = useCallback((s: ScheduleFields) => {
    schedTouched.current = true;
    setScheduleNow(s);
  }, []);
  const [confirm, setConfirm] = useState<Confirm | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [schedFolder, setSchedFolder] = useState<WorkFolder | null>(null);
  const [askFolder, setAskFolder] = useState(false);
  const touched = useRef(false);
  const plans = useFlightPlans();
  const kinds = useFlightKinds();
  const trimmed = text.trim();

  // A changed text answers a new question: the last one's error goes.
  useEffect(() => {
    setError("");
    setAskFolder(false);
  }, [trimmed]);

  // What the task's words say about when, shown in the fields before
  // anything is saved; the task is scheduled without those words.
  const cue = useMemo(() => scheduleFromText(trimmed), [trimmed]);
  useEffect(() => {
    if (!trimmed) schedTouched.current = false;
    if (schedTouched.current) return;
    setScheduleNow(cue ? cue.fields : defaultSchedule());
  }, [trimmed, cue]);

  useEffect(() => {
    if (!trimmed) {
      setData(null);
      setPicked(null);
      touched.current = false;
      return;
    }
    let live = true;
    const t = setTimeout(() => {
      api<WorkDestinations>("/api/work/destinations", { json: { text: trimmed, place: place === "new" ? "new" : "top", ...(here ? { here } : {}) } })
        .then((d) => {
          if (!live) return;
          setData(d);
          if (!touched.current) setSelected(preselectIndex(d));
        })
        .catch(() => live && setData(null));
    }, debounceMs);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [trimmed, place, debounceMs, here]);

  // Where the schedule runs: the folder picked here, else Enter's project,
  // else the server's.
  const folderNow: WorkFolder | null =
    schedFolder ?? lead?.repo ?? (data?.schedule?.repo?.path ? { path: data.schedule.repo.path, name: data.schedule.repo.name || folderName(data.schedule.repo.path) } : null);

  const routeName = useMemo(() => (route === JUST_THE_AGENT ? JUST_THE_AGENT_LABEL : plans.data?.find((p) => p.id === route)?.name), [route, plans.data]);
  const rows = useMemo(
    () => destRows(data, { picked, lead, routeName, schedule, text, scheduleIn: folderNow?.name || "" }),
    [data, picked, lead, routeName, schedule, text, folderNow?.name]
  );

  const select = useCallback((i: number) => {
    touched.current = true;
    setSelected(i);
    setConfirm(null);
  }, []);

  const finish = useCallback(
    (done: WorkDone) => {
      setBusy(false);
      setConfirm(null);
      setError("");
      touched.current = false;
      setPicked(null);
      setSchedFolder(null);
      setAskFolder(false);
      schedTouched.current = false;
      onDone?.(done);
    },
    [onDone]
  );

  // Send: the toast "Sent to api-auth" with Undo for 4 s, and nothing
  // reaches the session before then (omnibox/placer sendLater); its tile
  // then says "You sent: …".
  const sendTo = useCallback(
    (s: WorkSession) => {
      const viaMatch = !picked && data?.match?.title === s.title;
      const typed = trimmed;
      sendLater(
        {
          text: viaMatch ? data!.text : trimmed,
          target: s.title,
          how: viaMatch ? data!.match!.how : "picked",
          reason: viaMatch ? data!.match!.why : "picked in the work box",
          confidence: viaMatch ? data!.match!.confidence : "",
        },
        { onUndo: () => onUndo?.(typed) }
      );
      finish({ dest: "send", title: s.title });
    },
    [data, picked, trimmed, finish, onUndo]
  );

  const startNew = useCallback(
    async (startAnyway = false, repoPath?: string) => {
      setBusy(true);
      try {
        const r = await api<{ result?: { title?: string }; item?: { target?: string } }>("/api/router/send", {
          json: { text: trimmed, new: true, repo_path: repoPath || newRepo(data, lead)?.path || undefined, start_anyway: startAnyway || undefined },
        });
        const title = r.item?.target || r.result?.title || "";
        if (title && route !== JUST_THE_AGENT) {
          try {
            await api("/api/flights/start", { json: { title, plan_id: route } });
          } catch (err) {
            toast(`Started ${title}, but its route didn't start: ${errText(err)}`, { error: true });
          }
        }
        toast(title ? "Started " + title : "Started a new session");
        finish({ dest: "new", title });
      } catch (err) {
        setBusy(false);
        const body = err instanceof ApiError ? (err.body as { result?: { memory_confirm?: boolean; message?: string } } | null) : null;
        if (body?.result?.memory_confirm) {
          setConfirm({ text: (body.result.message || "This computer is short of memory") + " — start anyway?", yes: "Start anyway", go: () => void startNew(true, repoPath) });
          return;
        }
        setError("Couldn't start it: " + errText(err));
      }
    },
    [data, lead, trimmed, route, finish]
  );

  // The words name no project and there are several: ask where, then start
  // there; never General.
  const askNewFolder = useCallback(() => {
    openFolderPicker({
      title: "Where should it run?",
      start: data?.schedule?.folders?.[0]?.path || "",
      anchor: null,
      onPick: (path) => void startNew(false, path),
    });
  }, [data, startNew]);

  const saveIdeas = useCallback(async () => {
    const lines = taskLines(text);
    setBusy(true);
    try {
      await api("/api/ideas", { json: lines.length > 1 ? { texts: lines } : { text: trimmed } });
      toast(lines.length > 1 ? `Added ${lines.length} ideas to Your list` : "Saved as an idea in Your list");
      finish({ dest: "idea", ideas: Math.max(1, lines.length) });
    } catch (err) {
      setBusy(false);
      setError("Couldn't save it: " + errText(err));
    }
  }, [text, trimmed, finish]);

  const saveSchedule = useCallback(async () => {
    // No folder yet: ask for it right here, and send nothing.
    if (!folderNow) {
      setAskFolder(true);
      return;
    }
    const problem = scheduleProblem(schedule);
    if (problem) {
      setError(problem);
      return;
    }
    setBusy(true);
    try {
      // The server may number the name ("… 2") when another task has it.
      const prompt = cue?.prompt || trimmed;
      const asked = scheduleName(prompt);
      const d = await api<{ template?: { name?: string } }>("/api/templates", {
        json: { name: asked, prompt, program: data?.agent || undefined, repo_path: folderNow.path, schedule: scheduleBody(schedule) },
      });
      const name = d?.template?.name || asked;
      // "Scheduled: tonight at 9:00 PM", with Undo and Open (judge 7 newcomer 6).
      toast(scheduledLine(schedule), { message: name + " · in " + folderNow.name, ...scheduledActions([name], api, true) });
      finish({ dest: "schedule", title: name });
    } catch (err) {
      setBusy(false);
      setError(scheduleRefusal(errText(err)));
    }
  }, [data, trimmed, schedule, finish, folderNow, cue]);

  const pickFolder = useCallback((f: WorkFolder) => {
    setSchedFolder(f);
    setAskFolder(false);
    setError("");
  }, []);

  const otherFolder = useCallback(
    (anchor: HTMLElement | null) => {
      openFolderPicker({
        title: "Where should it run?",
        start: folderNow?.path || data?.schedule?.folders?.[0]?.path || "",
        anchor,
        onPick: (path) => pickFolder({ path, name: folderName(path) }),
      });
    },
    [folderNow, data, pickFolder]
  );

  const run = useCallback(
    (i: number) => {
      if (!trimmed || busy) return;
      setError("");
      const row = rows[i];
      if (!row) return;
      if (row.id === "send") {
        const s = row.session;
        if (!s) {
          setError("Pick a session under Wrong one?, or start a new one.");
          return;
        }
        const q = limitQuestion(s);
        if (q) {
          setConfirm({ text: q, yes: "Send anyway", go: () => void sendTo(s) });
          return;
        }
        void sendTo(s);
      } else if (row.id === "new") {
        if (lead?.repo === null) askNewFolder();
        else void startNew();
      }
      else if (row.id === "idea") void saveIdeas();
      else void saveSchedule();
    },
    [trimmed, busy, rows, lead, sendTo, startNew, askNewFolder, saveIdeas, saveSchedule]
  );

  const doRow = useCallback(
    (i: number) => {
      select(i);
      run(i);
    },
    [select, run]
  );

  /** For the box (or a place's own input): Tab cycles, Enter does. */
  const onKeyDown = useCallback(
    (e: KeyboardEvent<HTMLElement>) => {
      const k = workKey(e.nativeEvent ?? e, !!trimmed);
      if (!k) return;
      e.preventDefault();
      if (k === "do") {
        if (confirm) confirm.go();
        else run(selected);
      } else select(cycleDest(selected, k === "next" ? 1 : -1));
    },
    [trimmed, confirm, run, selected, select]
  );

  const pick = useCallback(
    (s: WorkSession) => {
      setPicked(s);
      select(0);
    },
    [select]
  );

  const viewProps: Omit<WorkBoxViewProps, "box"> = {
    rows,
    selected,
    onSelect: select,
    onDo: doRow,
    others: data ? [...(picked && data.match && data.match.title !== picked.title ? [data.match] : []), ...data.others.filter((o) => o.title !== picked?.title)] : [],
    onPick: pick,
    agent: data?.agent,
    project: newRepo(data, lead)?.name,
    route,
    onRoute: setRoute,
    plans: plans.data,
    kinds: kinds.data,
    schedule,
    onSchedule: setSchedule,
    scheduleFolder: folderNow,
    folders: data?.schedule?.folders || [],
    askFolder,
    onFolder: pickFolder,
    onOtherFolder: otherFolder,
    confirm: confirm ? { text: confirm.text, yes: confirm.yes } : null,
    onConfirm: () => confirm?.go(),
    onCancel: () => setConfirm(null),
    busy,
    error,
  };
  return { data, onKeyDown, viewProps, hasText: !!trimmed };
}

// --------------------------------------------------------------------------- //
// The box
// --------------------------------------------------------------------------- //
export type WorkBoxProps = {
  place?: WorkPlace;
  onDone?(done: WorkDone): void;
  placeholder?: string;
  autoFocus?: boolean;
  /** The text to start with. */
  initial?: string;
  id?: string;
};

export function WorkBox({ place = "top", onDone, placeholder, autoFocus, initial, id }: WorkBoxProps) {
  const [text, setText] = useState(initial ?? "");
  const done = useCallback(
    (d: WorkDone) => {
      setText("");
      onDone?.(d);
    },
    [onDone]
  );
  const wb = useWorkBox({ text, place, onDone: done });
  const rows = Math.min(6, Math.max(2, text.split("\n").length));
  const box = (
    <textarea
      className="wb-box"
      rows={rows}
      value={text}
      autoFocus={autoFocus}
      aria-label="Your task"
      placeholder={placeholder ?? "e.g. add a /health endpoint that returns the build version"}
      onChange={(e) => setText(e.target.value)}
      onKeyDown={wb.onKeyDown}
    />
  );
  if (!wb.hasText) return <div className="wb">{box}</div>;
  return <WorkBoxView {...wb.viewProps} box={box} id={id} />;
}
