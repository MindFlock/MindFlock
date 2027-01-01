/** Recently closed — one page for closed sessions AND what they left on disk.
 *
 * The "Workspaces on disk" dialog used to be a second, near-identical list of
 * the same directories seen from the other end, so the two were folded into this
 * one: "can I have this work back" and "can I have this disk back" are the same
 * question asked about the same directory. Rows carry both identities, and the
 * server (GET /api/recent) leaves out what neither question applies to —
 * protected base clones and cache refreshers, and anything a live session is
 * working in, which is the sidebar's business. It says how many it withheld, and
 * the header repeats that rather than quietly under-reporting the disk.
 *
 * Per row: reopen / delete / forget. Over the list: remove every UNUSED
 * worktree in one sweep — see recentRows.ts for the words it asks with, and
 * core/workspaces.py for why it can only ever take a worktree git generated.
 *
 * Every question is asked in ONE inline bar over the list, never with
 * confirm()/alert(): the desktop app implements neither, so there a native
 * confirm() returned false and every destructive button here silently did
 * nothing. Failures of a single row raise an error card (errorPop). */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ClosedReason } from "../../api/types";
import { api } from "../../api/client";
import { refreshInstances, refreshRecentlyClosed } from "../../state/queries";
import { useUi } from "../../state/store";
import { reopenFromList, reopenManyFromList } from "../../lib/sessionActions";
import { errorPop } from "../../lib/errorPop";
import { humanSize } from "../../lib/format";
import { matchesTokens, searchTokens } from "../../lib/rowSearch";
import { previewList } from "../../lib/rowSelection";
import { sortRows } from "../../lib/rowSort";
import { toast } from "../../lib/toast";
import { openSettings } from "../../lib/openSettings";
import { isPeerShareRow, PEER_SCREEN } from "../../lib/peer";
import { CONTINUE_LABEL, CONTINUE_TITLE, openPastSession } from "../../lib/sessionSearch";
import { DialogFilter } from "./DialogFilter";
import { Dialog } from "../ui/Dialog";
import { Icon } from "../../icons";
import { BulkRowBar, RowCheck, SelectAllCheck, useRowSelection } from "./rowSelect";
import { OftenUsed } from "./OftenUsed";
import { projectPaths, rowInProject, type OftenProject } from "../../lib/oftenUsed";
import { SortPicker, useSortPref, type SortOption } from "./SortPicker";
import {
  dirNote,
  dirtyChoices,
  dirtyMessage,
  entryLabel,
  foldLine,
  foldWorkers,
  nothingMessage,
  pruneMessage,
  prunedMessage,
  projectNote,
  rowSearchFields,
  rowSortValue,
  staleDays,
  sumBytes,
  whenText,
  whenTitle,
  type PruneResult,
  type RecentData,
  type RecentRow,
  branchStaysLine,
  closedRisks,
  refreshNote,
  endedBadge,
} from "./recentRows";

const SORTS: SortOption[] = [
  {
    key: "date",
    label: "Last used",
    defaultDir: "desc",
    asc: "oldest first",
    desc: "newest first",
  },
  { key: "name", label: "Branch / name", defaultDir: "asc", asc: "A → Z", desc: "Z → A" },
  {
    key: "size",
    label: "Size on disk",
    defaultDir: "desc",
    asc: "smallest first",
    desc: "largest first",
  },
];

/** The inline confirm bar's question. No `run` = a notice, answered with
 * `okLabel` alone. `alt` is a third answer (the dirty-worktree follow-up's
 * "only the clean ones"). */
interface Ask {
  text: string;
  okLabel: string;
  danger?: boolean;
  run?: () => void | Promise<void>;
  alt?: { label: string; run: () => void | Promise<void> };
}

/** The line a row carries when its session left without the user closing it
 * ("" for an ordinary close). Today that is only the engine dropping a session
 * at startup because its folder and tmux were gone — said plainly, with
 * whether the branch survives, since that branch is the only way back. */
export function reasonText(e: ClosedReason & { branch?: string | null }): string {
  const reason = (e.reason || "").trim();
  if (!reason) return "";
  if (reason === "workspace missing") {
    const head = "Workspace missing — removed at startup.";
    if (e.branch_exists && e.branch)
      return `${head} Branch ${e.branch} is still in the repo — check it out to recover the work.`;
    if (e.branch_exists) return `${head} Its branch is still in the repo.`;
    if (e.branch_exists === false) return `${head} Its branch is gone too.`;
    return head;
  }
  return reason.charAt(0).toUpperCase() + reason.slice(1) + ".";
}

/** A row whose directory this app may delete. An in-place session ran in the
 * user's OWN repo — that folder is never ours to remove (the server refuses it
 * too); a row whose directory is already gone has nothing to delete; and a
 * closed session can SHARE its worktree with a session that is still running
 * (a copy and its origin), where deleting the directory would pull the rug out
 * from under the live one — the server refuses that too. */
/** The toast after a Reopen here: Ctrl+Shift+T's words ("Reopened X"). */
/** The toast after a bulk Delete or Forget: "Deleted 3 items", or "Deleted 2
 * of 3 items" when some could not go. */
export function bulkDoneText(verb: string, done: number, total: number): string {
  if (done === total) return verb + " " + total + (total === 1 ? " item" : " items");
  return verb + " " + done + " of " + total + " items";
}

export { reopenedText } from "../../lib/sessionActions";

/** What the list leaves out, in words (newcomer judge 3: "2 in use hidden"
 * read twice): "not listed: 2 in use by running sessions". */
export function notListedText(active: number, kept: number, keptSize = ""): string {
  const parts = [
    active ? active + " in use by running sessions" : "",
    kept ? kept + " the app keeps" + (keptSize ? " (" + keptSize + ")" : "") : "",
  ].filter(Boolean);
  return parts.length ? "not listed: " + parts.join(", ") : "";
}

/** The clean-up button: what it does, by age ("Put away folders unused for
 * a week"; it was "Delete folders unused for a week", but each folder moves
 * whole to Left over › Put away: workspaces._remove_worktree_path →
 * holding.put, nothing is deleted). */
export function pruneLabel(days: number): string {
  const n = Math.round(days);
  return "Put away folders unused for " + (n === 7 ? "a week" : n + (n === 1 ? " day" : " days"));
}

/** The list's empty line while an Often used filter is on: "Nothing closed
 * in acme-api." (with the search, "Nothing in acme-api matches “x”."). */
export function emptyInProject(name: string, query = ""): string {
  return query.trim() ? `Nothing in ${name} matches “${query}”.` : `Nothing closed in ${name}.`;
}

function deletable(e: RecentRow): boolean {
  return e.exists && !e.tidied && !e.in_place && !!e.path && !e.active_session;
}

export function RecentDialog() {
  const open = useUi((s) => s.openDialog === "recent");
  const closeDialog = useUi((s) => s.closeDialog);
  // Saved names (rename aliases) are client-side and keyed by title — the
  // server's list has never heard of them, so the join happens here.
  const aliases = useUi((s) => s.aliases);
  const [data, setData] = useState<RecentData | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [query, setQuery] = useState("");
  // The Often used row's filter: only this project's rows (null = all).
  const [project, setProject] = useState<OftenProject | null>(null);
  // Each question gets a fresh `seq`, which keys the bar: a follow-up (the
  // dirty-worktree one) REMOUNTS it, so focus lands on its harmless answer
  // again instead of staying on the button just pressed — which, by position,
  // is now "Delete all N" and would take the dirty ones on a second Enter.
  const [ask, setAskState] = useState<(Ask & { seq: number }) | null>(null);
  const askSeq = useRef(0);
  const setAsk = useCallback(
    (a: Ask | null) => setAskState(a && { ...a, seq: ++askSeq.current }),
    []
  );
  const sort = useSortPref("mf_sort_recent", SORTS);
  const seq = useRef(0);

  /** `keepError` is for the paths that have something to say and then reload:
   * load() clears the error line first, so a "3 deletes failed: <why>" set
   * before it never reached the screen. */
  const load = useCallback(async (keepError = false, keepList = false): Promise<RecentData | null> => {
    const mySeq = ++seq.current;
    if (!keepError) setError("");
    // A Refresh keeps the list on screen while it reads again (no flash).
    if (!keepList) setData(null);
    let first: RecentData;
    try {
      first = await api<RecentData>("/api/recent");
    } catch (err) {
      // The guard belongs here too: a slow FAILED load must not blank a list a
      // later one already rendered (a Refresh during a server restart).
      if (mySeq !== seq.current) return null;
      setError((err as Error).message);
      setData({
        rows: [],
        stale_days: 7,
        hidden: {
          protected: 0,
          protected_names: [],
          protected_bytes: 0,
          active: 0,
          active_titles: [],
        },
        roots: [],
      });
      return null;
    }
    if (mySeq !== seq.current) return null;
    setData(first);
    // Sizes are a `du` per row and take seconds on a cold page cache, so the
    // rows render first and the numbers land when they land (the same two-pass
    // load the disk manager used).
    // The sizes land later, on their own; the caller has its rows now.
    void (async () => {
      let sized: RecentData;
      try {
        sized = await api<RecentData>("/api/recent?sizes=1");
      } catch {
        return;
      }
      if (mySeq !== seq.current) return;
      setData(sized);
    })();
    return first;
  }, []);

  // Refresh: reads the list again and says what it found beside the button
  // ("Up to date", "1 new"), so a press that changes nothing still answers.
  const [note, setNote] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const refresh = async () => {
    const before = data?.rows ?? null;
    setNote("");
    setRefreshing(true);
    const after = await load(false, true);
    setRefreshing(false);
    if (after) setNote(refreshNote(before, after.rows));
  };
  useEffect(() => {
    if (!note) return;
    const t = setTimeout(() => setNote(""), 4000);
    return () => clearTimeout(t);
  }, [note]);

  useEffect(() => {
    if (open) load();
  }, [open, load]);

  // Reopening the dialog must not silently hide rows behind last time's query
  // — nor greet you with last time's unanswered question.
  useEffect(() => {
    if (!open) {
      setQuery("");
      setProject(null);
      setAsk(null);
    }
  }, [open, setAsk]);

  const all = data?.rows || [];
  const aliasOf = useCallback(
    (e: RecentRow) => (e.title && aliases[e.title]) || "",
    [aliases]
  );
  // Sorting by size necessarily waits for the ?sizes=1 pass — until it lands
  // every size is null, which sortRows parks at the bottom, so the list holds
  // its previous order and then settles once. No flicker per row.
  const sorted = useMemo(
    () => sortRows(all, (e) => rowSortValue(e, sort.pref.key, aliasOf(e)), sort.pref.dir),
    [all, sort.pref, aliasOf]
  );
  const shown = useMemo(() => {
    const tokens = searchTokens(query);
    return sorted.filter(
      (e) => (!project || rowInProject(e, projectPaths(project))) && matchesTokens(rowSearchFields(e, aliasOf(e)), tokens)
    );
  }, [sorted, query, project, aliasOf]);
  const filtering = !!query.trim() || !!project;
  // Finished workers fold under their parent; a search shows every match.
  const items = useMemo(
    () => (filtering ? shown.map((row) => ({ row })) : foldWorkers(shown)),
    [shown, filtering]
  );
  const [openFolds, setOpenFolds] = useState<Set<string>>(() => new Set());

  const byId = useMemo(() => new Map(all.map((e) => [e.id, e])), [all]);
  // Both key lists follow the DISPLAY order: shift-ranges have to match what the
  // eye sees, and a bulk confirmation reads like the list it came from.
  const sel = useRowSelection(
    useMemo(() => sorted.map((e) => e.id), [sorted]),
    useMemo(() => shown.map((e) => e.id), [shown])
  );

  const totalBytes = useMemo(() => sumBytes(all), [all]);
  // Distinct directories, not rows: a worktree a session and its copy both
  // closed is two rows and one deletion (the sweep keys on the path), so
  // counting rows would advertise two and then remove one.
  const staleCount = useMemo(
    () => new Set(all.filter((e) => e.stale).map((e) => e.path)).size,
    [all]
  );

  if (!open) return null;

  const picked = sel.keys.map((id) => byId.get(id)).filter(Boolean) as RecentRow[];
  const label = (e: RecentRow) => entryLabel(e, aliasOf(e));
  const hidden = data?.hidden;
  const hiddenNote = notListedText(hidden?.active || 0, hidden?.protected || 0, hidden?.protected_bytes ? humanSize(hidden.protected_bytes) : "");

  /** Delete one row's directory. A closed session goes through its own entry, so
   * the row leaves the list in the same call — otherwise it would sit here
   * offering a Reopen that can only fail. */
  const removeOne = (e: RecentRow) =>
    e.source === "closed"
      ? api(`/api/recently-closed/${encodeURIComponent(e.id)}/forget`, {
          json: { wipe: true },
        })
      : api("/api/workspaces/delete", { json: { path: e.path } });

  /** Fan an action out over the selection, then reload once. */
  const runBulk = async (
    targets: RecentRow[],
    verb: string,
    act: (e: RecentRow) => Promise<unknown>
  ) => {
    if (!targets.length) return;
    setBusy(true);
    const results = await Promise.all(
      targets.map((e) =>
        act(e)
          .then(() => "")
          .catch((err) => (err as Error).message)
      )
    );
    setBusy(false);
    const failed = results.filter(Boolean);
    if (failed.length) setError(`${failed.length} ${verb} failed: ${failed[0]}`);
    toast(bulkDoneText(verb, results.length - failed.length, results.length));
    sel.clear();
    await load(failed.length > 0);
    refreshInstances();
    refreshRecentlyClosed();
  };

  const deleteSelected = async () => {
    const targets = picked.filter(deletable);
    const skipped = picked.length - targets.length;
    if (!targets.length) {
      setAsk({
        text: "None of the selected rows has a directory this app may delete — an in-place session runs in your own repo, and the others are already gone or still in use by a running session.\n\nUse Forget to drop a closed session from this list.",
        okLabel: "Got it",
      });
      return;
    }
    const sized = targets.filter((e) => e.size_bytes != null);
    const sum = sumBytes(sized);
    const risks = await closedRisks(targets);
    const msg =
      `Put away ${targets.length} director${targets.length === 1 ? "y" : "ies"}` +
      (sized.length ? ` (${humanSize(sum)}${sized.length < targets.length ? "+" : ""})` : "") +
      "?\n\n" +
      previewList(targets.map(label)) +
      "\n" +
      (skipped
        ? `\n${skipped} selected row${skipped === 1 ? " has" : "s have"} no directory this app may delete ` +
          `(an in-place session runs in your own repo, and one may be gone already or still in use by a ` +
          `running session) — ${skipped === 1 ? "it" : "they"} will be left alone.\n`
        : "") +
      (targets.every((e) => e.worktree)
        ? "\nA copy of the repo's branch and commits stay in the repository it came from; anything uncommitted, and anything git ignores, moves with the folder.\n"
        : "\nSome of these are full clones, not copies that share the repo — for those, everything moves with the folder, committed or not.\n") +
      (risks.length ? "\n" + branchStaysLine(targets, risks) : "") +
      "\nEach folder moves whole to Left over › Put away: Put back brings it back, Move to Trash there sends it to your Trash.";
    setAsk({
      text: msg,
      okLabel: `Delete ${targets.length}`,
      danger: true,
      run: () => runBulk(targets, "Deleted", removeOne),
    });
  };

  // The ticked rows a Reopen can bring back: closed sessions whose folder is
  // there (a shared folder reopens from People).
  const reopenable = picked.filter((e) => e.source === "closed" && e.exists && !isPeerShareRow(e));
  /** Reopen the ticked ones in one go (walk F21): the list goes and their
   * rows show at the click, as one row's Reopen does. */
  const reopenSelected = () => {
    if (!reopenable.length) return;
    const ents = reopenable.map((e) => ({ id: e.id, title: e.title || "" }));
    sel.clear();
    closeDialog();
    void reopenManyFromList(ents);
  };

  const forgetSelected = async () => {
    const targets = picked.filter((e) => e.source === "closed");
    if (!targets.length) {
      setAsk({
        text: "None of the selected rows is a closed session — there is nothing to remove from the list.\n\nUse Put away to move a leftover directory out of the way.",
        okLabel: "Got it",
      });
      return;
    }
    // Non-destructive on disk, but it drops the only Reopen handle these rows
    // have — worth one click to confirm at this scale.
    const msg =
      `Remove ${targets.length} closed session${targets.length === 1 ? "" : "s"} from the list?\n\n` +
      previewList(targets.map(label)) +
      "\n\nThe directories stay on disk (they come back as on-disk rows); the sessions leave this list, so Reopen is no longer offered.";
    setAsk({
      text: msg,
      okLabel: `Remove ${targets.length}`,
      run: () =>
        runBulk(targets, "Removed from the list:", (e) =>
          api(`/api/recently-closed/${encodeURIComponent(e.id)}/forget`, {
            json: { wipe: false },
          })
        ),
    });
  };

  /** Put away every worktree nothing has used for a week. Two round trips on
   * purpose: the first resolves the candidate list on the SERVER (no path this
   * page holds is ever what gets moved), and the confirmation shows exactly
   * that list before the second call does anything. */
  const pruneUnused = async () => {
    setError("");
    setBusy(true);
    let pre: PruneResult;
    try {
      pre = await api<PruneResult>("/api/workspaces/prune-worktrees", {
        json: { dry_run: true },
      });
    } catch (err) {
      setBusy(false);
      setError((err as Error).message);
      return;
    }
    setBusy(false);
    if (!pre.candidates?.length) {
      setAsk({ text: nothingMessage(pre), okLabel: "Got it" });
      return;
    }
    // Question one: the list. Question two, only when some of it holds
    // uncommitted work: all of it, or just the clean ones (or neither).
    setAsk({
      text: pruneMessage(pre),
      okLabel: `Put away ${pre.candidates.length}`,
      danger: true,
      run: () => {
        if (!pre.dirty_count) return sweep(false);
        const choice = dirtyChoices(pre);
        setAsk({
          text: dirtyMessage(pre),
          okLabel: choice.all,
          danger: true,
          run: () => sweep(true),
          alt: choice.clean ? { label: choice.clean, run: () => sweep(false) } : undefined,
        });
      },
    });
  };

  const sweep = async (includeDirty: boolean) => {
    setBusy(true);
    let done: PruneResult;
    try {
      done = await api<PruneResult>("/api/workspaces/prune-worktrees", {
        json: { dry_run: false, include_dirty: includeDirty },
      });
    } catch (err) {
      setBusy(false);
      setError((err as Error).message);
      return;
    }
    setBusy(false);
    toast(prunedMessage(done));
    if (done.failed?.length) setError(`Could not put away: ${done.failed.join(", ")}`);
    await load(!!done.failed?.length);
    refreshInstances();
    refreshRecentlyClosed();
  };

  // One row of the list (a fold opens into these too).
  const renderRow = (e: RecentRow) => {
    const gone = !e.exists;
    const a = aliasOf(e);
    const days = e.stale ? staleDays(e) : null;
    return (
      <div
        className={"recent-row" + (sel.has(e.id) ? " picked" : "")}
        key={e.id}
      >
        <RowCheck
          checked={sel.has(e.id)}
          title="Select (Shift-click to extend the range)"
          onToggle={(shift) => sel.toggle(e.id, shift)}
        />
        <div className="recent-info">
          {/* The saved name (rename alias) is the headline when there is
              one — it is the name the user gave this work, and it survives
              the session on purpose (see clearStaleAlias). Otherwise the
              session's name, then its branch under it (judge 5 daily 11:
              the cut-off branch led the row); then the directory's own
              name, which is all a row that was never a session has.
              The branch is NOT run through displayBranch() — that strips
              the prefix, and here the whole name is the point. */}
          <span
            className="recent-name"
            title={[
              a ? "Saved name: " + a : "",
              e.branch ? "Branch: " + e.branch : "",
              e.title ? "Session: " + e.title : "",
              e.repo ? "Folder: " + e.repo : "",
              e.path || "",
            ]
              .filter(Boolean)
              .join("\n")}
          >
            {label(e)}
          </span>
          <span className="recent-sub">
            {/* Keep the identities the headline displaced visible: the
                branch says what the work was, the title is what Reopen
                acts on and what a delete confirmation names. */}
            {e.branch && e.branch !== label(e) && (
              <span className="recent-slug muted">{e.branch}</span>
            )}
            {a && e.title && (
              <span className="recent-slug muted">{e.title}</span>
            )}
            {/* Which directory — an in-place session's branch is
                whatever its repo had checked out, so a column of them
                all say "main" without this. */}
            {dirNote(e, a) && (
              <span className="recent-slug muted">{dirNote(e, a)}</span>
            )}
            {/* Which project a worktree was for: its own path names
                the branch, so this is the only place the folder shows
                (and the filter finds the row by it). */}
            {projectNote(e) && projectNote(e) !== dirNote(e, a) && (
              <span className="recent-slug muted" title={"Folder: " + e.repo}>
                {projectNote(e)}
              </span>
            )}
            {/* The directory's kind, then the flags. `in-place` is a
                flag, so it is skipped here even if a payload puts it
                in `kind` — two identical badges read as a bug. */}
            {e.kind && e.kind !== "in-place" && (
              <span className="ws-badge kind">{e.kind}</span>
            )}
            {e.in_place && <span className="ws-badge kind">in-place</span>}
            {e.provisioned && <span className="ws-badge kind">provisioned</span>}
            {gone && <span className="ws-badge gone">copy of the repo gone</span>}
            {e.tidied && (
              <span
                className="ws-badge kind"
                title="Its folder was tidied away after it finished. Everything is in git: Reopen puts the folder back where it was."
              >
                saved in git
              </span>
            )}
            {!!e.ended?.length && (
              <span className="ws-badge kind" title={"Its close ended what it left running: " + e.ended.join(", ")}>
                {endedBadge(e.ended)}
              </span>
            )}
            {/* Only ever a CLOSED row: the server withholds the disk
                rows a live session is using. It means a still-running
                session shares this directory, which is why there is no
                Delete on this row. */}
            {e.active_session && (
              <span
                className="ws-badge active"
                title="A running session is still working in this directory"
              >
                in use: {e.active_session}
              </span>
            )}
            {/* The rows the sweep would take, marked — so the button in
                the header is checkable against the list instead of being
                a number you have to trust. */}
            {e.stale && (
              <span
                className="ws-badge stale"
                title={"No session is using this and nothing has touched it for over a week — " + pruneLabel(data?.stale_days ?? 7) + " would take it"}
              >
                unused {days}d
              </span>
            )}
            <span className="recent-when muted" title={whenTitle(e)}>
              {whenText(e)}
            </span>
            {e.size_bytes != null && (
              <span className="recent-size muted">{humanSize(e.size_bytes)}</span>
            )}
          </span>
          {reasonText(e as RecentRow & ClosedReason) && (
            <span className="recent-sub recent-reason muted">
              {reasonText(e as RecentRow & ClosedReason)}
            </span>
          )}
        </div>
        <div className="recent-actions">
          {/* A shared folder (People) reopens from its card — the
              generic Reopen is refused for it. */}
          {e.source === "closed" && isPeerShareRow(e) && (
            <button
              className="btn btn-secondary btn-sm recent-reopen recent-reopen-peer"
              title="A shared folder reopens from its card in People"
              onClick={() => openSettings(PEER_SCREEN)}
            >
              Reopen from People
            </button>
          )}
          {e.source === "closed" && !isPeerShareRow(e) && (
            <button
              className="btn btn-primary btn-sm recent-reopen"
              disabled={gone || busy}
              onClick={() => {
                // The pop-up goes and the row shows at the click;
                // a reopen the server refuses takes the row back
                // and says why (lib/sessionActions reopenFromList).
                closeDialog();
                void reopenFromList({ id: e.id, title: e.title || "" });
              }}
            >
              Reopen
            </button>
          )}
          {/* Continue it in a NEW session (same or another CLI)
              from a hand-off prompt built off its conversation —
              for when Reopen is not what you want: its CLI is out
              of usage, or the work should move to another agent. */}
          {e.source === "closed" && !isPeerShareRow(e) && (
            <button
              className="btn btn-secondary btn-sm recent-handoff"
              disabled={busy}
              title={CONTINUE_TITLE}
              onClick={() => openPastSession({ target: { closed_id: e.id }, title: label(e) })}
            >
              {CONTINUE_LABEL + "…"}
            </button>
          )}
          {deletable(e) && (
            <button
              className="btn btn-ghost btn-sm recent-wipe"
              disabled={busy}
              title={
                e.worktree
                  ? "Move this copy of the repo whole to Left over › Put away (its branch and commits stay in the repository it came from)"
                  : "Move this directory whole to Left over › Put away"
              }
              onClick={async () => {
                // Its branch stays (judge 10 daily 5): said, with the
                // commits on it that are nowhere else.
                const risks = await closedRisks([e]);
                setAsk({
                  text:
                    `Put away '${label(e)}'` +
                    (e.size_bytes != null ? ` (${humanSize(e.size_bytes)})` : "") +
                    "?\n" +
                    branchStaysLine([e], risks) +
                    "It moves whole to Left over › Put away: Put back brings it back, Move to Trash there sends it to your Trash.",
                  okLabel: "Delete",
                  danger: true,
                  run: async () => {
                    try {
                      await removeOne(e);
                    } catch (err) {
                      errorPop("Delete failed", (err as Error).message);
                      return;
                    }
                    load();
                    refreshInstances();
                    refreshRecentlyClosed();
                  },
                });
              }}
            >
              Put away
            </button>
          )}
          {e.source === "closed" && (
            <button
              className="btn btn-ghost btn-sm recent-forget"
              disabled={busy}
              title="Drop this closed session from the list (its directory stays on disk)"
              onClick={async () => {
                try {
                  await api(
                    `/api/recently-closed/${encodeURIComponent(e.id)}/forget`,
                    { json: { wipe: false } }
                  );
                } catch (err) {
                  errorPop("Forget failed", (err as Error).message);
                  return;
                }
                load();
                refreshRecentlyClosed();
              }}
            >
              Remove from the list
            </button>
          )}
        </div>
      </div>
    );
  };

  return (
    <Dialog
      size="L"
      id="recent-dialog"
      panelId="recent-panel"
      title="Recently closed"
      purpose="Closed sessions and what they left on disk. Reopen one to carry on, or delete it: its folder moves to Left over › Put away."
      onCancel={closeDialog}
    >
      <div className="dlg-filter-row">
        <SelectAllCheck
          state={sel.allState}
          onChange={sel.setAllVisible}
          label="Select every row shown"
          disabled={!shown.length}
        />
        <DialogFilter
          id="recent-filter"
          value={query}
          onChange={setQuery}
          placeholder="Filter by name, branch, folder, or path… (Ctrl+F)"
          onEscape={closeDialog}
        />
        <SortPicker
          id="recent-sort"
          options={SORTS}
          pref={sort.pref}
          onKey={sort.setKey}
          onFlip={sort.flip}
        />
      </div>
      <OftenUsed query={query} filter={project} onFilter={setProject} onLeave={closeDialog} />
      {!!picked.length && (
        <BulkRowBar
          count={picked.length}
          hiddenCount={sel.hiddenCount}
          noun="row"
          onClear={sel.clear}
        >
          <button
            className="btn btn-primary btn-sm"
            type="button"
            title={
              reopenable.length
                ? "Bring the selected closed sessions back, each where it was"
                : "None of the selected rows can be reopened here: it is not a closed session, its folder is gone, or it is a shared folder (reopen it from People)"
            }
            disabled={busy || !reopenable.length}
            onClick={reopenSelected}
          >
            {reopenable.length === picked.length || !reopenable.length ? "Reopen" : "Reopen " + reopenable.length}
          </button>
          <button
            className="btn btn-secondary btn-sm"
            type="button"
            title="Drop the selected closed sessions from this list (directories stay on disk)"
            disabled={busy}
            onClick={forgetSelected}
          >
            Remove from the list
          </button>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            title="Move the selected directories whole to Left over › Put away"
            disabled={busy}
            onClick={deleteSelected}
          >
            Put away
          </button>
        </BulkRowBar>
      )}
      <div id="recent-list">
        {data === null ? (
          <p className="muted">Loading…</p>
        ) : !shown.length ? (
          <p className="muted">
            {project && all.length
              ? emptyInProject(project.name, query)
              : query && all.length
                ? `Nothing matches “${query}”.`
                : "No closed sessions, and nothing left on disk."}
          </p>
        ) : (
          items.map((it) =>
            "fold" in it ? (
              <div className="recent-fold" key={"fold:" + it.fold}>
                <button
                  className="btn btn-ghost btn-sm recent-fold-toggle"
                  aria-expanded={openFolds.has(it.fold)}
                  title="Everything they did is in git; open to reopen one"
                  onClick={() =>
                    setOpenFolds((was) => {
                      const next = new Set(was);
                      if (next.has(it.fold)) next.delete(it.fold);
                      else next.add(it.fold);
                      return next;
                    })
                  }
                >
                  <Icon name={openFolds.has(it.fold) ? "chev-d" : "chev-r"} size={12} />{" "}
                  {foldLine(it.fold, it.rows.length)}
                </button>
                {openFolds.has(it.fold) && it.rows.map((e) => renderRow(e))}
              </div>
            ) : (
              renderRow(it.row)
            )
          )
        )}
      </div>
      {/* The sizes and the clean-up come after the list, quiet: the list
          and its Reopen are what you came for (newcomer judge 5, finding
          6). The sweep turns red only on its question (the ask strip's
          Delete). */}
      <div className="recent-bar">
        <span
          id="recent-total"
          className="muted"
          title={
            hidden?.protected_names?.length
              ? "Not listed (protected, the engine needs them): " +
                hidden.protected_names.join(", ")
              : ""
          }
        >
          {filtering ? `${shown.length} of ${all.length}` : all.length} item
          {(filtering ? all.length : shown.length) === 1 ? "" : "s"}
          {totalBytes ? ` · ${humanSize(totalBytes)}` : ""}
          {hiddenNote ? ` · ${hiddenNote}` : ""}
        </span>
        <button
          className="btn btn-ghost btn-sm"
          type="button"
          id="recent-prune"
          data-caps="git"
          title={
            "Move every copy of a repo no session is using and nothing has touched in " +
            `${Math.round(data?.stale_days ?? 7)} days to Left over › Put away. Repositories and clones are never touched.`
          }
          disabled={busy}
          onClick={pruneUnused}
        >
          {pruneLabel(data?.stale_days ?? 7)}
          {staleCount ? ` (${staleCount})` : ""}
        </button>
        <span id="recent-note" className="muted" role="status" aria-live="polite">
          {note}
        </span>
        <button className="btn btn-secondary btn-sm" type="button" id="recent-refresh" disabled={refreshing} onClick={() => void refresh()}>
          Refresh
        </button>
      </div>
      {ask && (
        // The bulk bar's look (.dlg-bulk / .dlg-bulk-acts), so the dialog keeps
        // one kind of strip; the inline styles only let a long question wrap
        // and scroll instead of stretching the panel.
        <div
          id="recent-ask"
          key={ask.seq}
          className="dlg-bulk"
          role="alertdialog"
          aria-label="Confirm"
          style={{ alignItems: "flex-start" }}
        >
          <span
            className="recent-ask-text"
            style={{
              whiteSpace: "pre-wrap",
              flex: 1,
              minWidth: 0,
              maxHeight: "32vh",
              overflowY: "auto",
              fontSize: 12,
            }}
          >
            {ask.text}
          </span>
          {/* The other answer, then Cancel, then the go-ahead at the far
              right (every footer's order). */}
          <div className="dlg-bulk-acts">
            {ask.alt && (
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={busy}
                onClick={() => {
                  const run = ask.alt!.run;
                  setAsk(null);
                  void run();
                }}
              >
                {ask.alt.label}
              </button>
            )}
            {/* Focus lands on the harmless answer: Enter never deletes. */}
            <button
              type="button"
              className={ask.run ? "btn btn-secondary btn-sm" : "btn btn-primary btn-sm"}
              autoFocus
              onClick={() => setAsk(null)}
            >
              {ask.run ? "Cancel" : ask.okLabel}
            </button>
            {ask.run && (
              <button
                type="button"
                className={ask.danger ? "btn btn-danger btn-sm" : "btn btn-primary btn-sm"}
                disabled={busy}
                onClick={() => {
                  const run = ask.run!;
                  // Cleared first, so a run that asks a follow-up wins.
                  setAsk(null);
                  void run();
                }}
              >
                {ask.okLabel}
              </button>
            )}
          </div>
        </div>
      )}
      <p id="recent-error" className="error">{error}</p>
    </Dialog>
  );
}
