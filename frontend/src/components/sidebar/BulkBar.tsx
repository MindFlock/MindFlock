/** Bulk session actions bar (port of renderBulkBar/bulkAction, section 9).
 *
 * Select mode (store `bulkMode`) starts from the rail itself: Ctrl/⌘-click a
 * row, Shift-click a range, or a row menu's **Select**. The picked rows are
 * highlighted where they sit — no checkboxes (frontend/src/__tests__/bulkBar.test.ts
 * pins that) and no second copy of the list — and this strip at the top of the
 * list ends them with one request (`POST /api/instances/end`). Esc leaves select mode
 * (with a question open, Esc answers Cancel first and keeps the picks).
 * The two end verbs are the row menu's:
 * **Close** (keeps worktrees) and **Delete…** (removes worktrees and branches),
 * each asked on an inline strip — never a native confirm(), which the desktop
 * app does not implement (it silently meant "no" and the bar did nothing).
 * **Delete missing…** (sessions whose folder is gone) asks the same way. */

import { useEffect, useState } from "react";
import { endSettled, useInstances } from "../../state/queries";
import { displayName, useUi } from "../../state/store";
import { isEditingTarget } from "../../lib/keymap";
import { retractToast, toast } from "../../lib/toast";
import { errorPop } from "../../lib/errorPop";
import { firstLine } from "../../lib/format";
import {
  beginEnd,
  deleteManyConfirmText,
  endMany,
  endRefused,
  folderInUseText,
  forgetClosed,
  keptRunningText,
  rememberClosed,
  reopenClosed,
  type EndKind,
  sessionsWord,
} from "../../lib/sessionActions";
import { Icon } from "../../icons";
import { MoveManyButton } from "./DeviceGroups";

type Ask = "close" | "delete" | "cleanmissing" | null;

/** What Escape does in select mode: answer an open question's Cancel (the
 * picks stay), else leave select mode. */
export function bulkEscape(ask: Ask): "cancel-ask" | "leave" {
  return ask ? "cancel-ask" : "leave";
}

/** A failure's reason, short enough for a line: its first line, clipped. */
export function shortReason(msg: string, max = 80): string {
  const line = firstLine(msg) || "error";
  return line.length > max ? line.slice(0, max - 1).trimEnd() + "…" : line;
}

/** The failure card's body: each session with why it failed ("a — reason; b — reason"). */
export function bulkFailText(failed: Array<{ name: string; why: string }>): string {
  return failed.map((f) => f.name + " — " + shortReason(f.why)).join("; ");
}

/** The bulk end toast's words: "Closed 4 sessions", or "Closed 3 of 4
 * sessions" when some stayed, plus the workers that stayed up. */
export function bulkEndText(verb: string, done: number, total: number, keptText: string | null): string {
  const n = done === total ? String(total) : `${done} of ${total}`;
  return `${verb} ${n} ${total === 1 ? "session" : "sessions"}` + (keptText ? " · " + keptText : "");
}

export function BulkBar() {
  const { data: instances = [] } = useInstances();
  const bulkMode = useUi((s) => s.bulkMode);
  const bulkSelected = useUi((s) => s.bulkSelected);
  const [ask, setAsk] = useState<Ask>(null);
  const [busy, setBusy] = useState(false);
  // Sessions holding a folder the last Delete could not remove (409).
  const [held, setHeld] = useState<string[]>([]);
  useEffect(() => {
    if (!bulkMode) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented || isEditingTarget(e.target as Element)) return;
      if (useUi.getState().openDialog) return;
      e.preventDefault();
      setAsk(null);
      if (bulkEscape(ask) === "leave") useUi.getState().setBulkMode(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [bulkMode, ask]);
  if (!bulkMode) return null;

  // A provisioning row has nothing to act on yet; everything else is listed.
  const rows = instances.filter((i) => !i.pending);
  const live = new Set(rows.map((i) => i.title));
  // Prune selections for sessions that vanished.
  const selected = rows.filter((i) => bulkSelected.has(i.title)).map((i) => i.title);
  const n = selected.length;
  const missingN = rows.filter((i) => selected.includes(i.title) && i.workspace_missing).length;
  const anyMissing = missingN > 0;

  /** End every selected session with one request. The rows leave the list
   * at the click, their panes are released and the toast (with its Undo, for
   * a Close) shows; then the answer says how many really ended, how many
   * workers stayed up and which folders are held, and the rows the server
   * refused come back. */
  const run = async (kind: EndKind) => {
    let titles = selected.slice();
    if (kind === "cleanmissing") {
      titles = titles.filter((t) => rows.some((i) => i.title === t && i.workspace_missing));
      if (!titles.length) return;
    }
    const verb = kind === "close" ? "Closed" : "Deleted";
    setAsk(null);
    setHeld([]);
    setBusy(true);
    // At the click.
    const before = beginEnd(titles);
    const request = endMany(kind, titles);
    let closed = titles.slice();
    const closedToast = (text: string) =>
      toast(text, {
        action: {
          label: "Undo",
          // Chained on the request: an Undo pressed before the answer waits
          // for it, then reopens what really closed.
          onClick: () => void request.then(() => reopenClosed(closed)),
          ariaLabel: "Undo closing " + sessionsWord(closed.length),
        },
        title: "Reopen them — click to Undo (Ctrl+Shift+T reopens one at a time)",
        duration: 7000,
      });
    const said = bulkEndText(verb, titles.length, titles.length, null);
    if (kind === "close") {
      // Like a single Close: each one is on the Ctrl+Shift+T stack, and the
      // toast's Undo reopens all of them at once.
      for (const t of titles) rememberClosed(t);
      closedToast(said);
    } else {
      toast(said);
    }
    const res = await request;
    setBusy(false);
    const done = new Set(res.done);
    closed = titles.filter((t) => done.has(t));
    useUi.getState().setBulk(res.done, false);
    setHeld(res.inUse);
    const refused = before.filter((b) => !done.has(b.title));
    if (kind === "close") for (const b of refused) forgetClosed(b.title);
    const keptText = keptRunningText({ children: new Array(res.kept).fill("") });
    if (refused.length || keptText) {
      // The words said at the click were not the whole story: say it again.
      retractToast(said);
      const text = bulkEndText(verb, res.done.length, titles.length, keptText);
      if (kind === "close" && res.done.length) closedToast(text);
      else toast(text, { duration: keptText ? 5000 : undefined });
    }
    // Folders in use are said on the bar itself (`held`); the rest on a card.
    const failed = res.failed.filter((f) => !/^Folder in use by /.test(f.why));
    if (failed.length)
      errorPop(
        (kind === "close" ? "Close" : "Delete") + " failed for " + sessionsWord(failed.length),
        bulkFailText(failed.map((f) => ({ name: displayName(f.title), why: f.why })))
      );
    await Promise.all([endRefused(refused), endSettled(res.done)]);
  };

  const hide = () => {
    const hid = selected.slice();
    const s = useUi.getState();
    for (const t of hid) {
      s.setHidden(t, true);
      if (s.focused === t) s.setFocused(null);
    }
    s.clearBulk();
    toast("Hid " + sessionsWord(hid.length), {
      action: {
        label: "Undo",
        onClick: () => {
          const st = useUi.getState();
          for (const t of hid) st.setHidden(t, false);
        },
        ariaLabel: "Undo hiding " + sessionsWord(hid.length),
      },
      duration: 5000,
    });
  };

  const setAll = (on: boolean) => useUi.getState().setBulk([...live], on);

  return (
    <div id="bulk-bar" className="bulk-open" role="group" aria-label="Bulk session actions">
      <div className="bulk-head">
        <span className="bulk-count">
          {n ? `${n} selected` : "Click sessions to select them"}
        </span>
        <div className="bulk-acts">
          <button type="button" onClick={() => setAll(n !== rows.length)} disabled={!rows.length}>
            {n === rows.length && n ? "None" : "All"}
          </button>
          <button
            type="button"
            className="bulk-done"
            title="Leave select mode (Esc)"
            aria-label="Leave select mode"
            onClick={() => useUi.getState().setBulkMode(false)}
          >
            <Icon name="x" size={14} />
          </button>
        </div>
      </div>
      {ask ? (
        <div className="bulk-ask" role="group" aria-label={ask === "close" ? "Close selected?" : "Delete selected?"}>
          <span className="bulk-q">
            {ask === "close"
              ? `Close ${sessionsWord(n)}? ${n === 1 ? "Its worktree stays" : "Their worktrees stay"}. Reopen from Recently closed.`
              : ask === "cleanmissing"
              ? `Delete ${sessionsWord(missingN)} whose folder is gone? ${missingN === 1 ? "It is" : "They are"} removed from the list.`
              : `Delete ${sessionsWord(n)}? ` +
                deleteManyConfirmText(rows.filter((i) => selected.includes(i.title)))}
          </span>
          <span className="bulk-acts">
            <button
              type="button"
              className={ask === "close" ? undefined : "danger"}
              disabled={busy}
              onClick={() => void run(ask)}
            >
              {ask === "close" ? "Close" : "Delete"}
            </button>
            {/* Focus lands on the harmless answer: Enter never destroys. */}
            <button type="button" autoFocus onClick={() => setAsk(null)}>
              Cancel
            </button>
          </span>
        </div>
      ) : (
        <div className="bulk-acts bulk-verbs">
          {/* Move to ▾ (./DeviceGroups): each moves at its own next pause. */}
          <MoveManyButton titles={selected} disabled={!n || busy} onDone={() => useUi.getState().clearBulk()} />
          <button
            type="button"
            title="Close selected sessions (keeps their worktrees)"
            disabled={!n || busy}
            onClick={() => setAsk("close")}
          >
            Close
          </button>
          <button type="button" title="Hide selected windows" disabled={!n || busy} onClick={hide}>
            Hide
          </button>
          {anyMissing && (
            <button
              type="button"
              title="Remove selected sessions whose workspace is gone (asks first)"
              disabled={busy}
              onClick={() => setAsk("cleanmissing")}
            >
              Delete missing…
            </button>
          )}
          <button
            type="button"
            className="danger"
            title="Delete selected sessions — removes their worktrees and branches (asks first)"
            disabled={!n || busy}
            onClick={() => setAsk("delete")}
          >
            Delete…
          </button>
        </div>
      )}
      {held.length > 0 && (
        <div className="bulk-held" role="status">
          <span>{folderInUseText(held)}</span>
          <button type="button" className="bulk-held-x" aria-label="Dismiss" title="Dismiss" onClick={() => setHeld([])}>
            <Icon name="x" size={14} />
          </button>
        </div>
      )}
    </div>
  );
}
