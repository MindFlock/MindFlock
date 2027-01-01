/** The top box's rows for a command word and part of a session's name
 * (judge 6 daily 2, verbOnName.ts): that command on that session leads, and
 * Enter on it does what the same row does for a full name ("close
 * theme-toggle": Close session, with its Undo). Several sessions: one row
 * each, the closest first. When the two closest fit equally well the first
 * row asks which one, and Enter on it only goes down to the first choice:
 * Enter never acts on a guess. */

import type { IconName } from "../../icons";
import { actionCtx, actionLabel, actionNote, sessionAction, type SessionActionId } from "../../lib/sessionActionTable";
import { instances, reopenFromList, resumeSession, selectSession } from "../../lib/sessionActions";
import { renameSession } from "../../lib/renameSession";
import { reviveSession, startSession } from "../../lib/revive";
import { deriveSessionState } from "../../lib/sessionState";
import { wakeSession } from "../../lib/wake";
import { lacks } from "../../lib/capabilities";
import { useUi } from "../../state/store";
import { reopenRowWords, type ClosedRow } from "./omniModel";
import { openSettings } from "../../lib/openSettings";
import { BRING_BACK, bringBack, requestMove } from "../devices/MoveToMenu";
import type { Instance } from "../../api/types";
import type { NameAsk, NameVerb } from "./verbOnName";

/** How a restart of `inst`'s agent carries on: with its conversation, or
 * (an agent that can't pick it up, lib/capabilities) the sentence saying it
 * starts a new one. */
function again(inst: Instance | undefined): string {
  const fresh = lacks(inst?.provider, "resume");
  return fresh ? ". " + fresh : ", with its conversation";
}

/** A row as the top box draws it (TopBox's Row, the fields used here). */
export interface VerbRow {
  key: string;
  kind: "lead" | "command";
  label: string;
  sub?: string;
  icon?: IconName;
  keepOpen?: boolean;
  moves?: boolean;
  run?: () => void;
}

/** The session action each command word runs. */
const ACTION: Record<Exclude<NameVerb, "open" | "move" | "reopen">, SessionActionId> = {
  close: "close",
  rename: "rename",
  sleep: "sleep",
  wake: "wake",
  pause: "pause",
};

const ICON: Record<NameVerb, IconName> = {
  close: "x",
  rename: "edit",
  move: "device",
  sleep: "moon",
  wake: "restart",
  open: "chev-r",
  pause: "pause",
  reopen: "restart",
};

/** "can't be closed now", "can't sleep now": the words for a command that
 * does not apply to the session right now. */
const CANT: Record<NameVerb, string> = {
  close: "can't be closed now",
  rename: "can't be renamed here",
  move: "can't move to another computer",
  sleep: "can't sleep now",
  wake: "isn't asleep",
  open: "can't be opened",
  pause: "can't be paused now",
  reopen: "can't be reopened",
};

/** "reopen release-notes", "restart flaky-ci" on one session (judge 7 daily
 * 1): closed, it comes back from Recently closed; its agent down, it starts
 * again; paused or asleep, it resumes or wakes; running, the row opens it
 * and says so. */
function reopenRow(r: { title: string; name: string }, closed: boolean, why: string, base: Omit<VerbRow, "label">): VerbRow {
  if (closed) {
    const c = r as ClosedRow;
    const w = reopenRowWords(c);
    return {
      ...base,
      key: base.key + ":closed",
      label: w.label,
      sub: why + w.sub,
      run: () => (c.exists ? void reopenFromList({ id: c.id, title: c.title }) : useUi.getState().openDialogFor("recent")),
    };
  }
  const inst = instances().find((i) => i.title === r.title);
  const ss = inst ? deriveSessionState(inst) : null;
  if (inst?.status === "paused")
    return { ...base, label: "Resume " + r.name, sub: why + "Paused · Enter starts the agent again in the same worktree", run: () => void resumeSession(r.title) };
  if (inst?.sleeping)
    return { ...base, label: "Wake " + r.name, sub: why + "Asleep · Enter starts the agent again" + again(inst), run: () => void wakeSession(r.title) };
  if (ss?.state === "offline" && ss.held)
    return { ...base, label: "Start " + r.name, sub: why + "Held after a crash · Enter starts its agent", run: () => void startSession(r.title) };
  if (ss?.state === "offline" && ss.restartable)
    return {
      ...base,
      label: (ss.restartLabel || "Restart") + " " + r.name,
      sub: why + "Its agent is down · Enter starts it again" + again(inst),
      run: () => void reviveSession(r.title),
    };
  return { ...base, label: "Open " + r.name, sub: why + "It is open and its agent is running · Enter opens it", icon: "chev-r", run: () => selectSession(r.title, { open: true }) };
}

/** The rows for `ask`. `computers` are your other computers (a move without
 * one named offers each); `choose` puts the cursor on the first session row. */
export function verbRows(
  ask: NameAsk<{ title: string; name: string }>,
  computers: readonly { device: string }[],
  choose: () => void
): VerbRow[] {
  const sure = (r: { title: string; name: string }) => r.name.toLowerCase() === ask.query || r.title.toLowerCase() === ask.query;
  const why = (r: { title: string; name: string }) => (sure(r) ? "" : "“" + ask.query + "” is part of its name · ");
  const rowsFor = (r: { title: string; name: string }, i: number): VerbRow[] => {
    const base = { key: "verb:" + ask.verb + ":" + r.title, kind: "command" as const, icon: ICON[ask.verb] };
    if (ask.verb === "open")
      return [{ ...base, label: "Open " + r.name, sub: why(r) + "Enter opens it", run: () => selectSession(r.title, { open: true }) }];
    if (ask.verb === "reopen" && ask.bringBack && !ask.closed[i] && r.title.includes("::")) {
      // It moved to another computer: Bring back is the move home (its
      // original here stays closed: one live copy).
      const there = (r as Partial<Instance>).device_label || r.title.slice(0, r.title.indexOf("::"));
      return [
        {
          ...base,
          key: base.key + ":back",
          label: BRING_BACK + " " + r.name + " to this computer",
          sub: why(r) + "From " + there + ", at its next pause, with its branch and changes",
          icon: "undo",
          run: () => void bringBack(r as unknown as Instance),
        },
      ];
    }
    if (ask.verb === "reopen") return [reopenRow(r, !!ask.closed[i], why(r), base)];
    const c = actionCtx(r.title);
    if (ask.verb === "move") {
      const a = sessionAction("moveToDevice");
      if (!a.enabled(c)) return [cant(r, base)];
      const to = ask.computer ? computers.filter((d) => d.device === ask.computer) : computers;
      if (!to.length)
        return [{ ...base, label: "Move " + r.name + " to another computer…", sub: "None of your other computers is joined yet · opens Settings › Your computers", run: () => openSettings("devices") }];
      return to.map((d) => ({
        ...base,
        key: base.key + ":" + d.device,
        label: "Move " + r.name + " to " + d.device,
        sub: why(r) + "At its next pause, with its branch and changes",
        run: () => requestMove(r.title, d.device, d.device),
      }));
    }
    const id = ACTION[ask.verb];
    const a = sessionAction(id);
    // "resume docs-refresh", paused or its agent down (not asleep): the row
    // that starts it again, as "reopen" gives (judge 14).
    if (ask.verb === "wake" && !a.enabled(c)) return [reopenRow(r, false, why(r), base)];
    if (!a.enabled(c)) return [cant(r, base, a.why?.(c) || "")];
    // "rename usage-report to usage-sql": the new name was said, so Enter
    // renames it, with Undo in the toast (judge 7 daily 1).
    const to = ask.to;
    if (id === "rename" && to)
      return [
        {
          ...base,
          key: base.key + ":to",
          label: "Rename " + r.name + " to " + to,
          sub: why(r) + "Enter renames it · Undo in the toast",
          run: () => void renameSession(r.title, to, { undo: true }),
        },
      ];
    return [{ ...base, label: actionLabel(id, c) + " — " + r.name, sub: why(r) + actionNote(id, c), run: () => a.run(r.title) }];
  };
  const cant = (r: { title: string; name: string }, base: Omit<VerbRow, "label">, said = ""): VerbRow => ({
    ...base,
    key: base.key + ":cant",
    label: r.name + " " + CANT[ask.verb],
    sub: (said ? said + " · " : "") + "Enter opens it",
    icon: "chev-r",
    run: () => selectSession(r.title, { open: true }),
  });
  const rows = ask.hits.flatMap(rowsFor);
  if (ask.tie) {
    const n = ask.hits.length;
    return [
      {
        key: "verb:which",
        kind: "lead",
        label: n + " sessions match “" + ask.query + "”: which one?",
        sub: "Enter or ↓ goes to the first · nothing is done until you choose one",
        icon: "st-asks",
        keepOpen: true,
        moves: true,
        run: choose,
      },
      ...rows,
    ];
  }
  return rows.map((r, i) => (i === 0 ? { ...r, kind: "lead" } : r));
}
