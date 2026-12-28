/** The top box's rows for a command word and part of a session's name
 * (judge 6 daily 2, verbOnName.ts): that command on that session leads, and
 * Enter on it does what the same row does for a full name ("close
 * theme-toggle": Close session, with its Undo). Several sessions: one row
 * each, the closest first. When the two closest fit equally well the first
 * row asks which one, and Enter on it only goes down to the first choice:
 * Enter never acts on a guess. */

import type { IconName } from "../../icons";
import { actionCtx, actionLabel, actionNote, sessionAction, type SessionActionId } from "../../lib/sessionActionTable";
import { selectSession } from "../../lib/sessionActions";
import { openSettings } from "../../lib/openSettings";
import { requestMove } from "../devices/MoveToMenu";
import type { NameAsk, NameVerb } from "./verbOnName";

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
const ACTION: Record<Exclude<NameVerb, "open" | "move">, SessionActionId> = {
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
};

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
    if (!a.enabled(c)) return [cant(r, base, a.why?.(c) || "")];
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
