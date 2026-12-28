/** New's one screen (SPEC §8.4.1, decision 87): work you type and start
 * now. No tabs, no rail:
 *
 *   the box            2 lines, grows to 6, focused; Enter starts,
 *                      Shift+Enter adds a line
 *   the hint line      what the box can do (startWords.BOX_HINT_LINES from
 *                      the first moment, BOX_HINT_NAME once it matters)
 *   "Send it there"    a running session that matches the task with
 *                      confidence: "This looks like api-auth's work · Send
 *                      it there instead" (writes `@api-auth` in front)
 *   the chips row      [logo] agent ▾ · @account ▾ · ⑂ folder ▾ · computer ▾
 *   Route              "Route · A list of stops a session goes through by
 *                      itself: … (the words table's one definition) · Ship
 *                      it is your default for new sessions", the route picker and its preview line
 *   Recently sent      collapsed: the last tasks sent, each with Send again
 *   footer             More options (the full form) · the amber line when
 *                      the route sends work out by itself · Cancel ·
 *                      Start ↵ with ▾ (Save as an idea in Your list instead
 *                      · Schedule it instead…)
 *
 * Two or more tasks in the box (work/ManyLines, T-175): a block under it
 * with the switch "3 sessions, one per line | One session with all 3
 * lines" and a row per task; with the first side the title is "3 new
 * sessions", the button "Start 3 sessions ↵" and Start ▾ keeps them as
 * ideas or timers, one per line.
 *
 * What 0.24's New could do stays here (work/SavedSetups, T-166): Saved
 * setups ▾ in the chips row, saved text and shared files at the box's
 * right end, and Start ▾'s "Save this setup…" and "File it as a ticket…".
 *
 * With `@name` at the front the box sends instead: the title says "Send to
 * a session", the chips and the route hide (they do not apply) and the
 * button says "Send to api-auth".
 *
 * Drawn from props: NewSessionDialog owns the state (the agent, the folder,
 * the account, the computer, the route) and the start itself, which goes
 * through the one start path (POST /api/instances with `plan`, `from:
 * "new"`). The menus are ui/Menu, the buttons ui/Button, the route picker
 * routes/RoutePicker. */

import { Fragment, useEffect, useRef, useState, type KeyboardEvent, type ReactNode, type RefObject } from "react";
import { Icon, type IconName } from "../../icons";
import type { FlightPlan, StepKindDef } from "../../lib/flights";
import { AgentLogo } from "../ui/AgentLogo";
import { Button } from "../ui/Button";
import { Kbd } from "../ui/Kbd";
import { onMac, platformKeys } from "../../lib/platform";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { RoutePickerView } from "../routes/RoutePicker";
import { hasOwnRoute } from "../routes/RouteList";
import { ScheduleWhen } from "./WorkBox";
import { defaultSchedule, scheduleFromText, scheduleProblem, scheduleWords, type ScheduleFields } from "./quickSchedule";
import { MANY_PURPOSE, ManyLines, manyStartLabel, manyTitle, overMaxWords, type LinePlace, type ManyLinesState } from "./ManyLines";
import { looksLike, placeWords, type LinePick } from "../../lib/linePlaces";
import {
  BOX_HINT_LINES,
  BOX_HINT_NAME,
  BOX_PLACEHOLDER,
  NO_DEFAULT_ROUTE,
  ROUTE_SAID_KEY,
  boxHintShown,
  routeSaysShown,
  NEW_PURPOSE,
  NEW_TITLE,
  ROUTE_SAYS,
  SEND_PURPOSE,
  SEND_TITLE,
  type BoxMatch,
} from "../dialogs/newSession/startWords";
import "../ui/dialog.css";
import "./newWorkWindow.css";

/** Most lines the box grows to before it scrolls. */
export const BOX_MAX_ROWS = 6;
export const BOX_MIN_ROWS = 2;

/** How many rows the box shows for `text`. */
export function boxRows(text: string): number {
  return Math.min(BOX_MAX_ROWS, Math.max(BOX_MIN_ROWS, text.split("\n").length));
}

/** Enter in the box: "start" (plain Enter), else null (Shift+Enter is a new
 * line; a composing IME keeps its Enter). */
export function boxKey(e: { key: string; shiftKey: boolean; altKey?: boolean; ctrlKey?: boolean; metaKey?: boolean; isComposing?: boolean }): "start" | null {
  if (e.key !== "Enter" || e.shiftKey || e.altKey || e.isComposing) return null;
  return "start";
}

/** One line of "Recently sent". */
export type RecentSent = { id: string; text: string; target: string; isNew: boolean; at: number };

/** "to api-auth · 2 h ago", "new session · just now". */
export function recentDetail(r: RecentSent, nowMs: number = Date.now()): string {
  const to = r.isNew || !r.target ? "new session" : "to " + r.target;
  const mins = Math.max(0, Math.round((nowMs - r.at * 1000) / 60000));
  const ago = mins < 1 ? "just now" : mins < 60 ? mins + " min ago" : mins < 60 * 24 ? Math.round(mins / 60) + " h ago" : Math.round(mins / 1440) + " d ago";
  return to + " · " + ago;
}

/** The head of New's frame: the title, ONE muted line, the × (ui/Dialog's
 * head, inside New's own frame). */
export function NewWorkHead({ title, purpose, onClose, titleId, help }: { title: ReactNode; purpose: ReactNode; onClose(): void; titleId?: string; help?: ReactNode }) {
  return (
    <div className="ui-dlg-head nw-head">
      <div className="ui-dlg-titles">
        <h2 id={titleId} className="ui-dlg-title">
          {title}
        </h2>
        <p className="ui-dlg-purpose">{purpose}</p>
      </div>
      {help}
      <button type="button" id="new-close" className="ui-dlg-x" aria-label="Close" title="Close · Esc" onClick={onClose}>
        <Icon name="x" size={16} />
      </button>
    </div>
  );
}

/** Where a pick leaves the focus on its chip: the chip row and the route row. */
export const PICK_ROWS = "#new-chips, #new-route-row";

/** After a route, agent, folder, account or computer is picked, the focus
 * goes back to the text, so Enter starts (judge 5 daily 8: it stayed on the
 * route chip, and Enter opened the picker again). Once the menu has closed
 * and handed the focus back to its chip; never when the pick opened
 * something else that holds the focus now (a dialog, the folder browser). */
export function backToText(box: HTMLTextAreaElement | null | undefined, doc: Document = document): void {
  setTimeout(() => {
    if (!box || !box.isConnected) return;
    const a = doc.activeElement;
    if (a && a !== doc.body && !a.closest(PICK_ROWS)) return;
    box.focus({ preventScroll: true });
  }, 0);
}

/** A chip's menu entries whose picks go back to the text (`backToText`); a
 * row that stays open (a toggle) and a submenu's own row leave it be. */
export function entriesBackToText(entries: MenuEntry[], box: () => HTMLTextAreaElement | null | undefined): MenuEntry[] {
  return entries.map((e) => {
    if (e.kind === "group") return e;
    if (e.submenu) return { ...e, submenu: entriesBackToText(e.submenu, box) };
    if (!e.onSelect || e.keepOpen) return e;
    const pick = e.onSelect;
    return {
      ...e,
      onSelect: () => {
        pick();
        backToText(box());
      },
    };
  });
}

/** A chip that opens a ui/Menu: `[icon] label ▾`. */
export function ChipMenu({
  id,
  label,
  icon,
  lead,
  title,
  menuLabel,
  entries,
}: {
  id: string;
  label: string;
  icon?: IconName;
  lead?: ReactNode;
  title?: string;
  menuLabel: string;
  entries: MenuEntry[];
}) {
  const m = useMenuTrigger<HTMLButtonElement>();
  return (
    <>
      <Button id={id} className="nw-chip" icon={lead ? undefined : icon} title={title} {...m.triggerProps}>
        {lead}
        <span className="nw-chip-label">{label}</span>
        <Icon name="chev-d" size={12} />
      </Button>
      {m.open && <Menu {...m.menuProps} label={menuLabel} entries={entries} width={300} />}
    </>
  );
}

export type ChipSpec = {
  label: string;
  title?: string;
  entries: MenuEntry[];
  /** The computer chip while this computer is short on memory and Where is
   * preset to one with room (SPEC §13.1 step 1, OD-64): one button,
   * "on mac-mini · memory tight here", whose click starts
   * the session here anyway, with no question. */
  short?: { why: string; onHere(): void };
};

/** Why Where points at another computer (SPEC §13.1 step 1). The spec's
 * own line reads "this computer is short on memory"; the words table says
 * "Memory: tight" for it, as the bars and the popover do. */
export const SHORT_HERE = "memory tight here";
/** The short chip's tooltip. */
export const SHORT_HERE_TITLE = "Click to start it on this computer anyway";

export type NewWorkWindowProps = {
  text: string;
  setText(t: string): void;
  boxRef?: RefObject<HTMLTextAreaElement | null>;
  /** Plain Enter in the box, Start, Ctrl+Enter. */
  onStart(): void;
  busy?: boolean;
  /** The running session the box is addressed to (`@name …`), or null. */
  sendTo: string | null;
  sendToAgent?: string;
  /** The other sessions named with it (`@a @b …`, T-176): each gets it too. */
  sendAlso?: readonly { title: string; agent: string }[];
  /** A name at the front that matches nothing (Send is disabled). */
  unknownName?: string;
  /** A confident match for "This looks like …'s work". */
  hint: BoxMatch | null;
  /** The box's tasks and the several-sessions switch (absent for a send). */
  many?: ManyLinesState;
  /** Each task's branch, in task order. */
  manyNames?: readonly string[];
  /** This computer's room for more sessions now (null: no limit known). */
  manyRoom?: number | null;
  /** Each line's place (lib/linePlaces), in task order, and its choice. */
  linePlaces?: readonly LinePlace[];
  onPlaceLine?(i: number, pick: LinePick | null): void;
  /** One line whose words point at another project: said under the box. */
  onePlace?: { name: string; onPick(): void } | null;
  /** Saved setups ▾, in the chips row after the agent and account. */
  setups?: ReactNode;
  /** The small buttons at the box's right end (saved text, shared files). */
  boxTools?: ReactNode;
  /** More rows for Start's split ▾ (Save this setup…, File it as a ticket…). */
  keepMore?: MenuEntry[];
  /** A row under the box (Save this setup's name). */
  below?: ReactNode;
  onSendInstead(title: string): void;
  agent: ChipSpec & { program: string };
  account: ChipSpec | null;
  folder: ChipSpec & { general: boolean };
  computer: ChipSpec | null;
  /** A line under the chips (the agent isn't installed, a missing folder). */
  note?: ReactNode;
  route: string;
  onRoute(id: string): void;
  plans?: readonly FlightPlan[] | null;
  kinds?: readonly StepKindDef[] | null;
  routeWhy?(id: string): string;
  /** "Ship it is your default for new sessions". */
  routeWhose: string;
  onNewRoute?(): void;
  /** The amber line beside Start ("Ship it will open a PR by itself"). */
  startNote: string;
  /** A small line under the box when it holds a draft kept from last time
   * ("Kept from last time · Clear"). */
  kept?: ReactNode;
  /** The line under the title for one new session when New's own isn't
   * true (a folder that is not a git project has no branch). */
  purpose?: string;
  recent: RecentSent[];
  onRecent(r: RecentSent): void;
  error?: string;
  onMore(): void;
  onCancel(): void;
  onIdea(): void;
  onSchedule(s: ScheduleFields): void;
  /** Open with "Schedule it instead…" already chosen (Incoming ›
   * Scheduled's "+ Schedule a task"). */
  scheduleFirst?: boolean;
  onClose(): void;
  titleId?: string;
  /** The dialog's tour ("?"), beside the ×. */
  help?: ReactNode;
};

export function NewWorkWindow(p: NewWorkWindowProps) {
  const [sched, setSchedNow] = useState<ScheduleFields | null>(p.scheduleFirst ? defaultSchedule() : null);
  const split = useMenuTrigger<HTMLButtonElement>();
  const has = !!p.text.trim();
  const sending = !!p.sendTo;
  const n = p.many?.tasks.length ?? 0;
  const several = !sending && !!p.many?.many;
  const canGo = has && !p.busy && !p.unknownName && !(several && overMaxWords(n));
  const localBox = useRef<HTMLTextAreaElement | null>(null);
  const boxRef = p.boxRef ?? localBox;
  const box = () => boxRef.current;
  // The fields follow the task's words ("tonight", "every Friday at 8")
  // until they are set by hand; "Back to Start" puts those words aside.
  const touched = useRef(false);
  const setSched = (s: ScheduleFields | null) => {
    touched.current = !!s;
    setSchedNow(s);
  };
  const cue = sending ? null : scheduleFromText(p.text);
  const cueKey = cue ? JSON.stringify(cue.fields) : "";
  const putAside = useRef("");
  useEffect(() => {
    if (!cue || touched.current || cueKey === putAside.current) return;
    setSchedNow(cue.fields);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cueKey]);
  // The schedule fields close when the box empties (not while it starts
  // empty: "+ Schedule a task" opens on them).
  const hadText = useRef(has);
  useEffect(() => {
    if (!has && hadText.current) {
      setSched(null);
      putAside.current = "";
    }
    hadText.current = has;
  }, [has]);
  const schedProblem = sched && has ? scheduleProblem(sched) : "";
  const canSchedule = canGo && !schedProblem;
  const backToStart = () => {
    putAside.current = cueKey;
    setSched(null);
  };

  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (boxKey({ ...e, isComposing: e.nativeEvent.isComposing }) !== "start") return;
    // Ctrl/⌘+Enter is the frame's (it starts too); stop here so it is once.
    e.preventDefault();
    e.stopPropagation();
    // With the schedule open, Enter schedules: nothing starts by mistake.
    if (sched) {
      if (canSchedule) p.onSchedule(sched);
    } else if (canGo) p.onStart();
  };

  // What a route is: said the first time New opens while the person has
  // no route of their own; after that the Route label's tooltip says it.
  const [saidBefore] = useState(routeSaidBefore);
  const ownRoute = Array.isArray(p.plans) ? hasOwnRoute(p.plans) : null;
  const routeSays = routeSaysShown({ ownRoute, saidBefore });
  useEffect(() => {
    if (routeSays) markRouteSaid();
  }, [routeSays]);
  const whoseShown = p.routeWhose && (routeSays || p.routeWhose !== NO_DEFAULT_ROUTE) ? p.routeWhose : "";
  const sendTargets = p.sendTo ? [{ title: p.sendTo, agent: p.sendToAgent || "" }, ...(p.sendAlso || [])] : [];
  const startLabel = sending ? (sendTargets.length > 1 ? "Send to " + sendTargets.length + " sessions" : "Send to " + p.sendTo) : several ? manyStartLabel(n) : "Start";
  const title = sending ? SEND_TITLE : several ? manyTitle(n) : NEW_TITLE;
  const purpose = sending ? SEND_PURPOSE : several ? MANY_PURPOSE : p.purpose || NEW_PURPOSE;
  return (
    <>
      <NewWorkHead title={title} purpose={purpose} onClose={p.onClose} titleId={p.titleId} help={p.help} />
      <div className="nf-body nw-body">
        <textarea
          id="new-box"
          data-tour="new-task"
          ref={boxRef}
          className="nw-box"
          aria-label="Your task"
          placeholder={BOX_PLACEHOLDER}
          rows={boxRows(p.text)}
          value={p.text}
          onChange={(e) => p.setText(e.target.value)}
          onPaste={p.many?.onPaste}
          onKeyDown={onKey}
          aria-describedby="new-box-hint"
        />
        <div className="nw-boxfoot">
          <p className="nw-boxhint" id="new-box-hint">
            {platformKeys(BOX_HINT_LINES, onMac())}{" "}
            <span className={boxHintShown(p.text) ? undefined : "mf-sr-only"}>{BOX_HINT_NAME}</span>
          </p>
          {!sending && p.boxTools}
        </div>
        {!sending && p.kept}
        {sending ? (
          <div className="nw-hintline" id="new-sendto">
            <Icon name="send" size={14} />
            <span>
              <b>
                Goes to{" "}
                {sendTargets.map((t, i) => (
                  <Fragment key={t.title}>
                    {i === 0 ? "" : i === sendTargets.length - 1 ? " and " : ", "}
                    {t.agent ? (
                      <span className="nw-logo">
                        <AgentLogo agent={t.agent} size={14} decorative />
                      </span>
                    ) : null}{" "}
                    {t.title}
                  </Fragment>
                ))}
                .
              </b>{" "}
              No new session starts.
            </span>
          </div>
        ) : p.unknownName ? (
          <div className="nw-hintline nw-bad" id="new-sendto" role="alert">
            <Icon name="x" size={14} />
            <span>{p.unknownName}</span>
          </div>
        ) : p.many?.shown ? (
          <ManyLines state={p.many} names={p.manyNames ?? []} room={p.manyRoom ?? null} places={p.linePlaces} onPlace={p.onPlaceLine} />
        ) : p.onePlace ? (
          <div className="nw-hintline" id="new-line-place">
            <Icon name="folder" size={14} />
            <span className="nw-grow">{looksLike(p.onePlace.name)}</span>
            <Button size="sm" id="new-line-place-pick" onClick={p.onePlace.onPick}>
              {placeWords(p.onePlace.name)}
            </Button>
          </div>
        ) : p.hint ? (
          <div className="nw-hintline" id="new-match">
            <Icon name="send" size={14} />
            <span className="nw-grow">
              This looks like{" "}
              <span className="nw-logo">
                <AgentLogo agent={p.hint.agent} size={14} decorative />
              </span>{" "}
              <b>{p.hint.title}</b>'s work
              <span className="muted"> · {p.hint.why.toLowerCase()}</span>
            </span>
            <Button size="sm" id="new-send-instead" onClick={() => p.onSendInstead(p.hint!.title)}>
              Send it there instead
            </Button>
          </div>
        ) : null}

        {!sending && (
          <>
            <div className="nw-chips" id="new-chips">
              <ChipMenu
                id="new-agent-chip"
                label={p.agent.label}
                lead={p.agent.program ? <AgentLogo agent={p.agent.program} size={14} decorative /> : undefined}
                icon="agent"
                title={p.agent.title}
                menuLabel="Agent"
                entries={entriesBackToText(p.agent.entries, box)}
              />
              {p.account && <ChipMenu id="new-account-chip" label={p.account.label} icon="account" title={p.account.title} menuLabel="Account" entries={entriesBackToText(p.account.entries, box)} />}
              {p.setups}
              <span className="nw-grow" />
              <ChipMenu id="new-folder-chip" label={p.folder.label} icon={p.folder.general ? "terminal" : "branch"} title={p.folder.title} menuLabel="Project folder" entries={entriesBackToText(p.folder.entries, box)} />
              {p.computer?.short ? (
                <Button id="new-computer-chip" className="nw-chip nw-chip-short" icon="device" title={SHORT_HERE_TITLE} onClick={p.computer.short.onHere}>
                  <span className="nw-chip-label">{p.computer.label}</span>
                  <span className="nw-chip-why">· {p.computer.short.why}</span>
                </Button>
              ) : (
                p.computer && <ChipMenu id="new-computer-chip" label={p.computer.label} icon="device" title={p.computer.title} menuLabel="Computer" entries={entriesBackToText(p.computer.entries, box)} />
              )}
            </div>
            {p.note}
            <div className="nw-route" id="new-route-row">
              <div className="nw-route-label">
                <b title={routeSays ? undefined : ROUTE_SAYS + (p.routeWhose ? " " + p.routeWhose : "")}>Route</b>
                {routeSays || whoseShown ? (
                  <span className="muted nw-route-says">
                    {routeSays ? ROUTE_SAYS : null}
                    {whoseShown ? (
                      <>
                        {routeSays ? " " : null}
                        <span id="new-route-whose">{whoseShown}</span>
                      </>
                    ) : null}
                  </span>
                ) : null}
              </div>
              <RoutePickerView value={p.route} onChange={(id) => (p.onRoute(id), backToText(boxRef.current))} plans={p.plans} kinds={p.kinds} why={p.routeWhy} onNewRoute={p.onNewRoute} label="Route" />
            </div>
          </>
        )}

        {p.recent.length > 0 && (
          <details className="nw-recent" id="new-recent">
            <summary>
              <Icon name="chev-r" size={12} /> Recently sent · {p.recent.length}
            </summary>
            <div className="nw-recent-list">
              {p.recent.map((r) => (
                <div className="nw-recent-row" key={r.id}>
                  <Icon name="send" size={14} />
                  <span className="nw-recent-text">{r.text}</span>
                  <span className="muted nw-recent-to">{recentDetail(r)}</span>
                  <Button size="sm" variant="quiet" title="Puts it back in the box" onClick={() => p.onRecent(r)}>
                    Send again
                  </Button>
                </div>
              ))}
            </div>
          </details>
        )}

        {sched && (
          <div className="nw-sched" id="new-schedule">
            <ScheduleWhen value={sched} onChange={setSched} className="nw" />
            <span className="nw-grow" />
            <Button size="sm" variant="quiet" onClick={backToStart}>
              Back to Start
            </Button>
            <Button size="sm" variant="primary" id="new-schedule-go" disabled={!canSchedule} onClick={() => p.onSchedule(sched)}>
              {several ? "Schedule them" : "Schedule it"} · {scheduleWords(sched)} <Kbd>↵</Kbd>
            </Button>
            {schedProblem ? (
              <p className="nw-sched-problem" role="alert">
                {schedProblem}
              </p>
            ) : null}
          </div>
        )}
        {!sending && p.below}
        {p.error ? (
          <p className="nw-error" id="new-error" role="alert">
            {p.error}
          </p>
        ) : null}
      </div>
      <div className="ui-dlg-foot nw-foot">
        <Button variant="quiet" id="new-describe-skip" data-tour="new-more" className="ui-dlg-quiet" onClick={p.onMore} title="The folder's details, the model, a name, plan first, launch flags, templates">
          More options
        </Button>
        <span className="ui-dlg-spacer" />
        {!sending && p.startNote ? (
          <span className="nw-startnote" id="new-startnote" title="Pick Just the agent if you only want the agent to work and stop">
            <Icon name="push" size={14} /> {p.startNote}
          </span>
        ) : null}
        <Button onClick={p.onCancel} id="new-cancel">
          Cancel
        </Button>
        <span className="nw-split">
          {/* While the schedule is open, Schedule it is the one primary
              button and Enter's: Start stays, plain, for starting now. */}
          <Button variant={sched ? "secondary" : "primary"} id="new-describe-start" data-tour="new-start" disabled={!canGo} onClick={p.onStart}>
            {p.busy ? "Starting…" : startLabel} {sched ? null : <Kbd>↵</Kbd>}
          </Button>
          {!sending && (
            <Button variant={sched ? "secondary" : "primary"} icon="chev-d" id="new-start-more" aria-label="Other ways to keep it" disabled={!has || !!p.busy} {...split.triggerProps} />
          )}
        </span>
        {split.open && (
          <Menu
            {...split.menuProps}
            label="Other ways to keep it"
            align="end"
            width={300}
            entries={[
              { id: "idea", label: several ? "Save them as ideas in Your list instead" : "Save as an idea in Your list instead", icon: "idea", onSelect: p.onIdea },
              { id: "schedule", label: several ? "Schedule them instead…" : "Schedule it instead…", icon: "schedule", onSelect: () => setSched(cue ? cue.fields : defaultSchedule()) },
              ...(p.keepMore || []),
            ]}
          />
        )}
      </div>
    </>
  );
}

/** New has said what a route is before, in this browser. */
function routeSaidBefore(): boolean {
  try {
    return typeof localStorage !== "undefined" && localStorage.getItem(ROUTE_SAID_KEY) === "1";
  } catch {
    return false;
  }
}

function markRouteSaid(): void {
  try {
    localStorage.setItem(ROUTE_SAID_KEY, "1");
  } catch {
    /* storage unavailable */
  }
}
