/** Open windows as sidebar rows — full members of the session list.
 *
 * Every non-session window in the grid (MindFlock logs, system logs, the
 * assistant chat, verify watch windows, extension panes like a database table)
 * gets a row in the SAME list as the sessions, with no heading of its own:
 * these are windows, and the rail is the list of windows. The rows are
 * first-class: they carry the same Alt+N number badge, drag to reorder among
 * the sessions (ONE saved order holds both — a window's order key is its grid
 * sentinel, the same key it already answers to in the MRU and the grid rows),
 * select on click exactly as a session row does, and close on ✕ (the pane
 * heads carry the same ✕; both run the same close).
 *
 * Verify SESSIONS stay off the rail on purpose (they are not work); this lists
 * their WINDOWS, which is a different statement: "a watch window is open" —
 * closing the row closes the window, never the run. Rendered inside the
 * #instance-list <ul> so the rows inherit the .inst vocabulary. */

import { useSyncExternalStore } from "react";
import { useUi, windowKey, type SpecialKind } from "../../state/store";
import { actionsMode } from "../../lib/rowMarks";
import { isRailNarrow, subscribeRailFit } from "./railFit";
import { closeExtPaneByKey } from "../../extensions/host";
import { selectWindow } from "../../lib/sessionActions";
import { rowDndProps, type RowDndCallbacks } from "./rowDnd";
import { AssistantChip } from "../AssistantChip";
import { useAssistantActivity } from "../../state/queries";
import { Icon } from "../../icons";

const FIXED_TITLES: Record<SpecialKind, string> = {
  logs: "MindFlock logs",
  syslogs: "System logs",
  chat: "Assistant",
  home: "Home",
};

export interface WindowRow {
  /** The window's order key AND grid sentinel (windowKey) — the one name it
   * goes by everywhere: the saved drag order, the MRU, the grid rows, and the
   * pane's data-title. */
  key: string;
  title: string;
  /** Small kind chip; "" for the fixed windows whose titles say it already. */
  kind: string;
  close(): void;
}

/** Every open window as a rail row, in open order. The ONE builder — the
 * sidebar renders these and the keymap host numbers their keys, so Alt+N and
 * the badges can never disagree about what the Nth row is. */
export function windowRows(s: {
  specialOpen: SpecialKind[];
  verifyPanes: string[];
  extPanes: Array<{ key: string; title: string }>;
}): WindowRow[] {
  return [
    // Home's row is the list's first row of its own (components/home/HomeRow).
    ...s.specialOpen.filter((kind) => kind !== "home").map((kind) => ({
      key: windowKey(kind),
      title: FIXED_TITLES[kind],
      kind: "",
      close: () => useUi.getState().toggleSpecial(kind),
    })),
    ...s.verifyPanes.map((session) => ({
      key: windowKey("verify", session),
      title: session,
      kind: "verify",
      // Closes the WINDOW; the verify run keeps going and the Verify dialog
      // can reopen it for as long as the session exists.
      close: () => useUi.getState().closeVerifyPane(session),
    })),
    ...s.extPanes.map((p) => ({
      key: windowKey("ext", p.key),
      title: p.title,
      kind: "",
      // Through the host, not the store: the keep-alive body behind the pane
      // must be disposed along with its grid slot.
      close: () => closeExtPaneByKey(p.key),
    })),
  ];
}

interface ItemProps extends RowDndCallbacks {
  row: WindowRow;
  idx: number;
  /** Draw the Alt+N number (off in the calm first hour). */
  numbered?: boolean;
  onScreen: boolean;
  dropCue: "above" | "below" | null;
}

/** One window row — the same shape as a session row (grip, Alt+N number,
 * status lane, title, chip, ✕), minus everything that only means anything for
 * a session (stage chips, the actions menu, rename). */
export function WindowRowItem({ row, idx, numbered = true, onScreen, dropCue, ...dnd }: ItemProps) {
  const railNarrow = useSyncExternalStore(subscribeRailFit, isRailNarrow, isRailNarrow);
  const num = numbered && idx < 9 ? String(idx + 1) : "";
  return (
    <li
      className={
        "inst window-row" + (onScreen ? " active" : "") + (dropCue ? ` drop-${dropCue}` : "")
      }
      data-title={row.key}
      {...rowDndProps(row.key, dnd)}
    >
      {/* On a narrow rail its ✕ is drawn over the name's line on hover, like
          a session row's (lib/rowMarks actionsMode), so the chips stay in
          one column. */}
      <div
        className={"inst-row" + (actionsMode(railNarrow, onScreen) === "over" ? " acts-over" : "")}
        onClick={() => selectWindow(row.key)}
      >
        <span className="grip" title="Drag to reorder">
          <Icon name="grip" size={14} />
        </span>
        <span className="idx" title={num ? `Ctrl+${num} / Alt+${num} to focus` : ""}>{num}</span>
        <span className="win-icon" aria-hidden="true">
          ▦
        </span>
        <span className="meta">
          <span className="title" title={row.title}>
            {row.title}
          </span>
        </span>
        {/* The Assistant is the one window with an AGENT behind it, so it is
            the one window with something to say about itself: running / asked
            you a question / done. Same chip a session row wears, in the same
            slot — the row is in the same list, and "running" has to mean the
            same thing whichever row you read it on. */}
        {row.key === windowKey("chat") && <AssistantRowChip />}
        {row.kind && <span className="stagechip win-kind">{row.kind}</span>}
        {/* A window has no session menu, but holds the ⋮'s slot so its chip
            lines up with the session rows' chips. */}
        <span className="row-kebab-slot" aria-hidden="true" />
        <button
          className="kill"
          title="Close window"
          aria-label="Close window"
          onClick={(e) => {
            e.stopPropagation();
            row.close();
          }}
        >
          <Icon name="x" size={14} />
        </button>
      </div>
    </li>
  );
}

/** The Assistant row's chip — except "Offline". The row exists exactly while
 * its window is open, and opening the window starts the assistant, so an
 * "Offline" reading here is a probe that lagged the launch (it read as a dead
 * session sitting among the work). Nothing is better than a wrong claim; a
 * real answer (running, waiting on you, done) still shows. */
function AssistantRowChip() {
  const { data } = useAssistantActivity();
  if (!data || data.activity === "offline") return null;
  return <AssistantChip />;
}
