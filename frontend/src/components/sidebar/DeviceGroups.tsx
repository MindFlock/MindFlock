/** One group per computer in the sidebar (SPEC §5.2, §13.1.1): the
 * computer's name and its session count, an 11 px muted label with no box,
 * and its ⋯ (for this computer: Move idle sessions to › · Sleep idle
 * sessions; for another: what concerns the computer itself).
 *
 * Drag a row onto a computer to move it there. While a session row is
 * dragged, every computer of yours shows as a drop line with its free
 * memory ("mac-mini · 9.8 GB free"); one that cannot take this session is
 * greyed with the reason ("work-pc · Codex isn't signed in there") and a
 * drop on it does nothing. A computer with no sessions has no group, except
 * while a row is dragged (DropLines). Dropping a row that is part of the
 * selection moves the whole selection; each goes at its own next pause. */

import { useRef, useState, type DragEvent } from "react";
import { api } from "../../api/client";
import type { Instance } from "../../api/types";
import { Icon } from "../../icons";
import { toast } from "../../lib/toast";
import { openDevicesFor } from "../../lib/deviceActions";
import { refreshInstances, queryClient } from "../../state/queries";
import { useUi } from "../../state/store";
import { isRemote } from "../../lib/playbooks";
import { deriveSessionState } from "../../lib/sessionState";
import { sleepSession } from "../../lib/wake";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { Confirm } from "../ui/Confirm";
import type { PlacementDecision } from "../../lib/placement";
import { deviceMenuEntries, GroupMenu } from "./PeopleGroups";
import { deviceCounts } from "./railPin";
import { ROW_MIME } from "./rowDnd";
import { pickStateOf, pressGroup } from "./rowPick";
import {
  cachedComputers,
  moveManyEntries,
  moveManyHead,
  moveTargets,
  requestMove,
  useMoveData,
  MOVE_TO,
  type MoveTarget,
} from "../devices/MoveToMenu";
import "./DeviceGroups.css";

// ---- drop lines -------------------------------------------------------------

/** A computer as a drop line while a row is dragged: `can` takes the drop;
 * `info` is its free memory, or why it cannot take this session. */
export interface DropMark {
  can: boolean;
  info: string;
}

/** Each computer's drop mark for the dragged session (pure: the vitest
 * pins it). The computer the session is on now gets none. */
export function dropMarks(targets: MoveTarget[]): Map<string, DropMark> {
  const out = new Map<string, DropMark>();
  for (const t of targets) out.set(t.key, t.why ? { can: false, info: t.why } : { can: true, info: t.room || "can take it" });
  return out;
}

/** The session a drag carries, when it is one of this computer's sessions
 * (a window's key starts with U+0000; another computer's row moves from
 * there). */
export function draggedSession(dragging: string | null | undefined): string {
  if (!dragging || dragging.startsWith("\u0000") || isRemote({ title: dragging })) return "";
  return dragging;
}

/** The drop marks while `dragging` is a session of this computer: its
 * placement answer is read at the drag's start, so the reasons are this
 * session's. Empty when nothing is dragged. */
export function useDropMarks(dragging: string | null, insts: Instance[]): { marks: Map<string, DropMark>; targets: MoveTarget[] } {
  const title = draggedSession(dragging);
  const inst = title ? insts.find((i) => i.title === title) ?? null : null;
  useMoveData(!!inst, inst);
  if (!inst) return { marks: new Map(), targets: [] };
  const decision = queryClient.getQueryData<PlacementDecision>(["placement-move-decide", inst.title]) ?? null;
  const targets = moveTargets({ computers: cachedComputers(), decision });
  return { marks: dropMarks(targets), targets };
}

/** The titles a drop of `title` moves: the whole selection when the row is
 * part of it, else the row alone. This computer's own only. */
export function dropTitles(title: string, selected: ReadonlySet<string>): string[] {
  const all = selected.has(title) ? [title, ...[...selected].filter((t) => t !== title)] : [title];
  return all.filter((t) => !isRemote({ title: t }) && !t.startsWith("\u0000"));
}

/** A group label's (or drop line's) drag props and its class. The pointer
 * over it counts enters and leaves (a drag event's relatedTarget is often
 * empty), so its children never flicker the tint off. */
function useDropLine(mark: DropMark | null | undefined, onDrop?: (title: string) => void, key?: string) {
  const [over, setOver] = useState(false);
  const depth = useRef(0);
  if (!mark) {
    depth.current = 0;
    return { className: "", title: "", handlers: {} };
  }
  const ours = (ev: DragEvent) => mark.can && ev.dataTransfer.types.includes(ROW_MIME);
  const handlers = {
    onDragEnter: (ev: DragEvent) => {
      if (!ours(ev)) return;
      depth.current += 1;
      if (!over) setOver(true);
    },
    onDragOver: (ev: DragEvent) => {
      // A computer that can't take it never accepts the drop.
      if (!mark.can) return;
      if (!ev.dataTransfer.types.includes(ROW_MIME)) return;
      ev.preventDefault();
      ev.dataTransfer.dropEffect = "move";
      if (!over) setOver(true);
    },
    onDragLeave: (ev: DragEvent) => {
      if (!ours(ev)) return;
      depth.current = Math.max(0, depth.current - 1);
      if (depth.current === 0) setOver(false);
    },
    onDrop: (ev: DragEvent) => {
      depth.current = 0;
      setOver(false);
      if (!mark.can || !ev.dataTransfer.types.includes(ROW_MIME)) return;
      ev.preventDefault();
      const title = ev.dataTransfer.getData(ROW_MIME);
      if (title && key) (onDrop || dropOn(key))(title);
    },
  };
  return {
    className: " is-drop" + (mark.can ? "" : " is-cant") + (over ? " is-over" : ""),
    title: mark.info,
    handlers,
  };
}

/** Drop `title` (and the selection it is part of) on computer `key`. */
function dropOn(key: string) {
  return (title: string) => {
    const name = cachedComputers().find((c) => c.key === key)?.name || key;
    const s = useUi.getState();
    for (const t of dropTitles(title, s.bulkSelected)) requestMove(t, key, name);
  };
}

/** While a session row is dragged: a drop line for each computer that has
 * no group drawn (`drawn`), so every computer is a place to drop it. */
export function DropLines({ targets, marks, drawn }: { targets: MoveTarget[]; marks: Map<string, DropMark>; drawn: ReadonlySet<string> }) {
  const shown = targets.filter((t) => !drawn.has(t.key));
  if (!shown.length) return null;
  return (
    <>
      {shown.map((t) => (
        <DropLine key={t.key} target={t} mark={marks.get(t.key)!} />
      ))}
    </>
  );
}

function DropLine({ target, mark }: { target: MoveTarget; mark: DropMark }) {
  const d = useDropLine(mark, undefined, target.key);
  return (
    <li
      className={"device-group drop-line" + d.className}
      data-device={target.key}
      data-drop={target.key}
      title={d.title}
      aria-label={target.name + ", " + mark.info}
      {...d.handlers}
    >
      <span className="dev-toggle" aria-hidden="true">
        <span className="dev-caret">
          <Icon name="device" size={12} />
        </span>
        <span className="dev-name">{target.name}</span>
        <span className="dev-dropinfo">{mark.info}</span>
      </span>
    </li>
  );
}

// ---- this computer's ⋯ ---------------------------------------------------------

/** The idle sessions of this computer (they can go at once; a working one
 * would wait for its pause): idle, asleep or finished, not another's. */
export function idleHere(insts: Instance[]): string[] {
  return insts
    .filter((i) => !isRemote(i))
    .filter((i) => deriveSessionState(i).state === "idle")
    .map((i) => i.title);
}

/** The idle sessions of this computer that are still awake: what Sleep
 * idle sessions can put to sleep (an asleep one's sleep answers 409). */
export function sleepableHere(insts: Instance[]): string[] {
  const asleep = new Set(insts.filter((i) => i.sleeping).map((i) => i.title));
  return idleHere(insts).filter((t) => !asleep.has(t));
}

/** This computer's group ⋯ (SPEC §13.1.1): Move idle sessions to › (the
 * computers; each goes at once, it is idle) · Sleep idle sessions (the
 * `sleepable` ones: idle and still awake). Greyed, saying why, when none is
 * idle or all are asleep already. */
export function sessionsMenuEntries(idle: string[], hasOthers: boolean, sleepable: string[] = idle, sleep?: { press: () => void; why: string }): MenuEntry[] {
  const none = idle.length ? undefined : "none is idle";
  const noneAwake = none ?? (sleepable.length ? undefined : sleep?.why || "they are asleep already");
  const out: MenuEntry[] = [];
  if (hasOthers)
    out.push({
      id: "move-idle",
      label: MOVE_TO.replace(/^Move/, "Move idle sessions"),
      icon: "k-move",
      disabled: none,
      submenu: none ? undefined : moveManyEntries(idle),
    });
  out.push({
    id: "sleep-idle",
    label: "Sleep idle sessions",
    icon: "moon",
    disabled: noneAwake,
    detail: sleepable.length ? String(sleepable.length) : undefined,
    onSelect: () => (sleep ? sleep.press() : sleepable.forEach((t) => void sleepSession(t))),
  });
  return out;
}

// ---- the group label ---------------------------------------------------------------

/** A device section's header: "▾ This device   15 · 6 need you", or another
 * device's host name (as the device reports it — never re-cased or cut) with its
 * own counts. The header is the section's fold toggle. Its ⋯ holds what
 * concerns the device itself — "Not one of your devices yet · Add to my
 * devices…", Connect…, Disconnect… — so none of it sits in the session list.
 * The needs-you count is the attention tone, as everywhere. */
export function DeviceHeader(props: {
  devKey: string;
  label: string;
  /** Its session count; null while it can't be read (see `offline`). */
  count: number | null;
  /** What is wrong with the device, in the count's place ("no MindFlock"). */
  offline?: string;
  /** How many of its sessions need you; 0 draws nothing. */
  needs?: number;
  /** The Needs you scope of this computer ("" = this one; a peer's group
   * has none). With needs above 0 its count is a button to that list (S19). */
  needsScope?: string;
  collapsed: boolean;
  title: string;
  showForget: boolean;
  /** A peer link's group: the peer's name (the ⇄ marker says so). */
  peer?: string;
  /** That peer's link is down (its rows are remembered, greyed). */
  peerOffline?: boolean;
  /** The device's own line for the ⋯ menu (lib/fleet sidebarDeviceNote). */
  note?: string;
  /** "add": Add to my devices… (Settings → Your devices on it); "connect":
   * Your devices → Advanced's pasted-token pairing with this device
   * preselected, for a MindFlock too old to join. */
  action?: "add" | "connect" | null;
  /** A person's group: its ⋯ rows (./PeopleGroups personMenuEntries). */
  menu?: MenuEntry[];
  /** Rows for the sessions on this computer, first in its ⋯ (Move idle
   * sessions to ›, Sleep idle sessions). */
  sessionsMenu?: MenuEntry[];
  /** While a session row is dragged: this computer as a drop line. */
  drop?: DropMark | null;
  /** Its sessions, for the header's tick box (./rowPick): all ticked or
   * let go at once. Absent: no box (a person's group). */
  pickTitles?: string[];
  onToggle(): void;
}) {
  // The Disconnect forgets the device's token — pairing it again is the only
  // way back — so it asks first, with ui/Confirm (never confirm(): the
  // desktop app has none).
  const [armed, setArmed] = useState(false);
  const disconnect = async () => {
    setArmed(false);
    try {
      await api(`/api/devices/${encodeURIComponent(props.devKey)}/disconnect`, {
        method: "POST",
      });
      toast("Disconnected " + props.label);
      refreshInstances();
    } catch (err) {
      toast("Disconnect failed: " + (err as Error).message);
    }
  };
  const counts = deviceCounts(props.count ?? 0, props.needs || 0);
  // The count opens Needs you for this computer while some need you.
  const jump = !!props.needs && props.needsScope !== undefined && !props.offline && !props.drop;
  // The ⋯ (./PeopleGroups GroupMenu, on ui/Menu): a person's rows, or the
  // computer's — its note as the head, Add to my devices… / Connect…, and
  // Disconnect…, which asks on the strip below.
  const own =
    props.menu ??
    deviceMenuEntries({
      note: props.note,
      action: props.action,
      canDisconnect: props.showForget,
      onAction: () => openDevicesFor({ device: props.devKey }),
      onDisconnect: () => setArmed(true),
    });
  const entries: MenuEntry[] = props.sessionsMenu?.length
    ? [...props.sessionsMenu, ...(own.length ? [{ kind: "group" as const }, ...own] : [])]
    : own;
  const dropProps = useDropLine(props.drop, undefined, props.devKey);
  const pickTitles = props.pickTitles || [];
  const pickState = useUi((s) => pickStateOf(s.bulkSelected, pickTitles));
  const picking = useUi((s) => s.bulkMode);
  return (
    <>
      <li
        className={
          "device-group" +
          (props.peerOffline ? " peer-offline" : "") +
          (props.needs ? " has-needs" : "") +
          (pickTitles.length ? " can-pick" : "") +
          (picking ? " is-picking" : "") +
          dropProps.className
        }
        title={props.drop ? dropProps.title : props.title + (counts.needs ? "  ·  " + counts.needs : "")}
        data-device={props.devKey}
        {...dropProps.handlers}
      >
        {/* Its tick box (./rowPick), in the rows' tick-box column: every
            session of this computer at once. */}
        {pickTitles.length > 0 && !props.drop && (
          <button
            type="button"
            className={"row-pick dev-pick" + (pickState !== "off" ? " is-on" : "")}
            role="checkbox"
            aria-checked={pickState === "some" ? "mixed" : pickState === "on"}
            aria-label={(pickState === "on" ? "Unselect" : "Select") + " every session on " + props.label}
            title={(pickState === "on" ? "Unselect" : "Select") + " its " + pickTitles.length + (pickTitles.length === 1 ? " session" : " sessions")}
            onClick={() => pressGroup(pickTitles)}
          >
            <span className="row-pick-box" aria-hidden="true">
              {pickState === "on" ? <Icon name="check" size={12} /> : pickState === "some" ? <span className="row-pick-dash" /> : null}
            </span>
          </button>
        )}
        {/* The header is the fold toggle: a real button, so Tab reaches it and
            a screen reader hears whether the group is open. */}
        <button
          type="button"
          className="dev-toggle"
          aria-expanded={!props.collapsed}
          aria-label={
            props.label +
            (props.count != null ? ", " + props.count + (props.count === 1 ? " session" : " sessions") : "") +
            (props.offline ? ", " + props.offline : "")
          }
          onClick={props.onToggle}
        >
          <span className="dev-caret" aria-hidden="true">
            <Icon name={props.collapsed ? "chev-r" : "chev-d"} size={12} />
          </span>
          {props.peer && (
            // Connected / offline, before the name — the row chips' dot.
            <span className={"dev-peer-dot" + (props.peerOffline ? " off" : "")} aria-hidden="true" />
          )}
          <span className="dev-name">{props.label}</span>
          {props.peer && (
            <span className="dev-peer" title={`Shared by ${props.peer} over a peer link`} aria-hidden="true">
              <Icon name="device" size={12} />
            </span>
          )}
          {props.drop ? <span className="dev-dropinfo">{props.drop.info}</span> : null}
          {jump ? null : (
            <span className="dev-counts" aria-hidden="true" title={counts.needs || undefined}>
              {props.offline ? (
                <span className="dev-count off">{props.offline}</span>
              ) : (
                <span className="dev-count">{counts.total}</span>
              )}
            </span>
          )}
        </button>
        {/* No needs-you number on the label (SPEC §5.2: a muted name and its
            session count, no box): the count says it in its tooltip, and
            while some need you the count opens Needs you for this computer
            (SPEC §12.2 S19). */}
        {jump ? (
          <button
            type="button"
            className="dev-counts dev-count-jump"
            title={counts.needs + " — open Needs you for " + props.label}
            aria-label={counts.needs + " on " + props.label + ". Open Needs you for this computer"}
            onClick={() => useUi.getState().openDecisions({ scope: { device: props.needsScope } })}
          >
            <span className="dev-count">{counts.total}</span>
          </button>
        ) : null}
        <GroupMenu
          label={props.label}
          entries={entries}
          head={props.note ? { icon: "device", title: props.label, sub: props.note } : undefined}
          flagged={!!props.action}
          title={props.note ? props.note + " — more" : undefined}
        />
      </li>
      {armed && props.showForget && (
        <Confirm
          id="device-forget-confirm"
          title={"Disconnect " + props.label + "?"}
          body="This forgets its token: its sessions leave this list until you pair it again. Their work stays on that computer."
          verb="Disconnect"
          destructive
          onCancel={() => setArmed(false)}
          onConfirm={() => void disconnect()}
        />
      )}
    </>
  );
}

// ---- several at once: the selection bar's Move to ▾ ------------------------

/** The selection's **Move to ▾** (SPEC §5.2.1): the same computers; each
 * selected session moves at its own next pause. */
export function MoveManyButton({ titles, disabled, onDone }: { titles: string[]; disabled?: boolean; onDone?: () => void }) {
  const m = useMenuTrigger();
  useMoveData(m.open);
  const mine = titles.filter((t) => !isRemote({ title: t }));
  return (
    <>
      <button
        type="button"
        {...m.triggerProps}
        title={mine.length ? "Move them to another of your computers. Each goes at its own next pause" : "They run on other computers: move them from there"}
        disabled={disabled || !mine.length}
      >
        {MOVE_TO} <Icon name="chev-d" size={12} />
      </button>
      {m.open && (
        <Menu
          {...m.menuProps}
          label={moveManyHead(mine.length)}
          head={{ icon: "k-move", title: moveManyHead(mine.length) }}
          entries={moveManyEntries(mine, onDone)}
        />
      )}
    </>
  );
}
