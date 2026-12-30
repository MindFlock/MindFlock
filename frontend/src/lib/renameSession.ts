/** Renaming a session renames the SESSION: its title, on the server
 * (`POST /api/instances/{title}/rename {to}`). There is no hidden second
 * name any more — what the rail shows is what the session is called, in the
 * API, on the phone, in a push, to an agent.
 *
 * The browser keys a lot by title (the rail order, the grid rows, the MRU,
 * the Sky's layout, a pane's last tab, …), so a rename has to carry all of it
 * to the new title, or the renamed session would come back as a stranger at
 * the bottom of the rail with none of its layout. `moveSessionTitle` is the
 * one place that does that. It runs after this browser's own rename answers,
 * on a `session.renamed` event from another browser (lib/aliasSync), and for
 * each session the boot alias migration renamed — so it is idempotent: the
 * renaming browser gets its own answer AND the event, and the second call
 * finds nothing left under the old title.
 *
 * Old renames (aliases, `mf_aliases`) still show through `displayName` until
 * the boot seed migrates them (lib/aliasSync); one the server could not
 * migrate (the name is taken, or not a valid title) stays a label. */

import { ApiError, instApi } from "../api/client";
import type { Instance } from "../api/types";
import { queryClient, refreshInstances } from "../state/queries";
import { useUi } from "../state/store";
import { renameCodemapSeen } from "./codemapSeen";
import { errorPop } from "./errorPop";
import { errMsg } from "./format";
import { focusSpot, keepFocusAcrossRename, PANE_TERMINAL, type FocusSpot } from "./renameFocus";
import { loadSkyLayout, renameSkyLine, saveSkyLayout, SKY_POS_KEY } from "./skyLayout";
import { renameNodePos } from "./skyNodePos";
import { toast } from "./toast";
import { isPopoutWindow, isPoppedOut, renamePopout } from "./popout";
import { useFamilyOpen } from "./familyFold";
import { holdRename } from "./renameHold";
import { renameRefusal, splitDevice } from "./windowName";

/** The title-keyed localStorage this moves (key → shape). Listed for a
 * reviewer (the inventory test pins it): a new title-keyed key belongs here
 * AND in moveSessionTitle. */
export const TITLE_KEYED_STORAGE: Readonly<Record<string, string>> = {
  cs_order: "list of titles (+ window sentinels): the rail's drag order",
  cs_mru: "list of titles (+ sentinels): most recently used",
  cs_gridrows: "rows of titles: Terminals layout",
  mf_hidden: "list of titles hidden from Terminals",
  mf_familyopen: "list of parent titles whose workers are open on the rail (lib/familyFold)",
  mf_aliases: "{title: label} — the old renames: the renamed title's is dropped",
  cs_lasttab: "{title: tab} — a pane's last tab",
  mf_thread_seen: "{title: ms} — when its Team run tab was last looked at",
  mf_codemap_seen: "{title: s} — when its Map was last looked at (lib/codemapSeen)",
  mf_sky_layout: "{title: line layout} — the Overview (lib/skyLayout)",
  mf_sky_pos: "{title: {x, y}} — the Overview's older positions record",
  mf_sky_node_pos: "{chain key = title: {node: pos}} — a chain's free nodes (lib/skyNodePos)",
};

/** Transient store fields that name a session, moved too. */
export const TITLE_KEYED_STATE = [
  "focused",
  "railOrder",
  "verifyPanes",
  "bulkSelected",
  "bulkAnchor",
  "railClicked",
  "dialogTarget",
  "threadComposeTarget",
  "mapFocus",
  "diffFocus",
] as const;

/** A window token for a verify run's pane (store windowKey("verify", t)). */
const VERIFY = "\u0000verify:";

type Listener = (from: string, to: string) => void;
const listeners = new Set<Listener>();

/** For state a module keeps by title outside the store (a Thread draft, the
 * last commit message, the Sky's layout in component state): called on every
 * move, after the store's. Returns the unsubscribe. */
export function onSessionRenamed(fn: Listener): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

/** A Map keyed by title: `from`'s entry moves to `to` (kept when `to` already
 * has one). With `values`, a value naming `from` (an addressee) follows too. */
export function renameMapKey<V>(m: Map<string, V>, from: string, to: string, opts: { values?: boolean } = {}): void {
  if (m.has(from)) {
    if (!m.has(to)) m.set(to, m.get(from) as V);
    m.delete(from);
  }
  if (opts.values) for (const [k, v] of m) if ((v as unknown) === from) m.set(k, to as unknown as V);
}

function persist(key: string, value: unknown): void {
  // A pop-out window never writes the main window's saved layout: it holds a
  // copy read at its load, and writing that back would undo the main window's
  // newer state (lib/popout). The main window moves its own on the same event.
  if (isPopoutWindow()) return;
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* storage unavailable: the move holds for this page */
  }
}

function readObj(key: string): Record<string, unknown> | null {
  try {
    const v = JSON.parse(localStorage.getItem(key) || "null");
    return v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

/** Move every piece of this browser's per-session state from title `from` to
 * title `to`. Idempotent; a no-op for an empty or unchanged pair. */
export function moveSessionTitle(from: string, to: string): void {
  if (!from || !to || from === to) return;
  const tok = (t: string) => (t === from ? to : t === VERIFY + from ? VERIFY + to : t);
  /** The list with `from` swapped for `to` — the same array when nothing
   * changed; a `to` already present keeps its first place. */
  const swap = (list: readonly string[]): string[] => {
    if (!list.some((t) => tok(t) !== t)) return list as string[];
    const seen = new Set<string>();
    const out: string[] = [];
    for (const t of list.map(tok)) if (!seen.has(t)) (seen.add(t), out.push(t));
    return out;
  };
  /** The record with `from`'s entry under `to` (a `to` entry already there
   * wins), or the same record. */
  const rekey = <V>(rec: Record<string, V>): Record<string, V> => {
    if (!(from in rec)) return rec;
    const next: Record<string, V> = { ...rec };
    if (!(to in next)) next[to] = next[from];
    delete next[from];
    return next;
  };

  // Its own window (lib/popout), when it is in one, follows the new title.
  if (isPoppedOut(from)) renamePopout(from, to);

  const s = useUi.getState();
  const patch: Record<string, unknown> = {};

  const order = swap(s.order);
  if (order !== s.order) (patch.order = order), persist("cs_order", order);
  const mru = swap(s.mru);
  if (mru !== s.mru) (patch.mru = mru), persist("cs_mru", mru);
  const rows = s.gridRows.map(swap);
  if (rows.some((r, i) => r !== s.gridRows[i])) (patch.gridRows = rows), persist("cs_gridrows", rows);
  const rail = swap(s.railOrder);
  if (rail !== s.railOrder) patch.railOrder = rail;
  const verify = swap(s.verifyPanes);
  if (verify !== s.verifyPanes) patch.verifyPanes = verify;

  if (s.hidden.has(from)) {
    const hidden = new Set(swap([...s.hidden]));
    patch.hidden = hidden;
    persist("mf_hidden", [...hidden]);
  }
  // Workers fold by default; a family the person opened stays open.
  useFamilyOpen.getState().rename(from, to);
  if (s.bulkSelected.has(from)) patch.bulkSelected = new Set(swap([...s.bulkSelected]));
  if (s.bulkAnchor === from) patch.bulkAnchor = to;
  if (s.railClicked === from) patch.railClicked = to;

  // The old rename was a label over the title; the title IS the name now.
  // A label still kept for the new title is one from a dead session. A
  // rename asked for again while this one was on its way (a → b → c) keeps
  // showing its newest name: the label moves on to the new title.
  const flight = flights.get(from);
  if (flight) {
    flights.delete(from);
    flights.set(to, flight);
  }
  const carry = flight && flight.latest !== splitDevice(to)[1] ? flight.latest : "";
  if (from in s.aliases || to in s.aliases || carry) {
    const aliases = { ...s.aliases };
    delete aliases[from];
    delete aliases[to];
    // In-flight labels (this one's and any other's) are never saved.
    const saved = { ...aliases };
    for (const k of flights.keys()) delete saved[k];
    if (carry) aliases[to] = carry;
    patch.aliases = aliases;
    persist("mf_aliases", saved);
  }

  const lastTab = rekey(s.lastTab);
  if (lastTab !== s.lastTab) (patch.lastTab = lastTab), persist("cs_lasttab", lastTab);
  const seen = rekey(s.threadLastSeen);
  if (seen !== s.threadLastSeen) (patch.threadLastSeen = seen), persist("mf_thread_seen", seen);

  if (s.focused === from) patch.focused = to;
  if (s.dialogTarget === from) patch.dialogTarget = to;
  const ct = s.threadComposeTarget;
  if (ct && (ct.title === from || ct.to === from))
    patch.threadComposeTarget = { ...ct, title: tok(ct.title), to: tok(ct.to) };
  if (s.mapFocus?.title === from) patch.mapFocus = { ...s.mapFocus, title: to };
  if (s.diffFocus?.title === from) patch.diffFocus = { ...s.diffFocus, title: to };

  if (Object.keys(patch).length) useUi.setState(patch as never);

  // Outside the store.
  renameCodemapSeen(from, to);
  renameNodePos(from, to);
  const layout = loadSkyLayout();
  const moved = renameSkyLine(layout, from, to);
  if (moved !== layout) saveSkyLayout(moved);
  const oldPos = readObj(SKY_POS_KEY);
  if (oldPos && from in oldPos) persist(SKY_POS_KEY, rekey(oldPos));

  // A listing taken before the rename that lands after it keeps the new
  // name (lib/renameHold); the session's row tells it from a new one of the
  // old name.
  holdRename(from, to, rowOf(from) || rowOf(to));

  // The snapshot's row: under its new name now, rather than a beat of the
  // old one until the refetch.
  queryClient.setQueryData<Instance[]>(["instances"], (prev) => {
    if (!prev || !prev.some((r) => r.title === from || r.parent === from)) return prev;
    const hasTo = prev.some((r) => r.title === to);
    return prev
      .filter((r) => !(hasTo && r.title === from))
      .map((r) =>
        r.title === from || r.parent === from
          ? { ...r, title: r.title === from ? to : r.title, parent: r.parent === from ? to : r.parent }
          : r
      );
  });

  for (const fn of listeners) {
    try {
      fn(from, to);
    } catch {
      /* one holder's trouble is not the rename's */
    }
  }
}

/** The answer of POST /api/instances/{title}/rename. */
export interface RenameAnswer {
  title: string;
  from: string;
  unchanged?: boolean;
}

/** A rename on its way to the server, keyed by the title the server still
 * knows the session by. `latest` is the name the person asked for last: a
 * second rename while the first is under way (a → b, then b → c) only
 * changes it, and goes to the server once the first has answered. */
interface Flight {
  latest: string;
  done: Promise<string>;
}
const flights = new Map<string, Flight>();

/** The name session `title` is being renamed to right now ("" when no
 * rename of it is under way). */
export function renamePending(title: string): string {
  return flights.get(title)?.latest || "";
}

/** `<device>::<title>` for a session on the same computer as `like`. */
function onSameComputer(like: string, bare: string): string {
  const [dev] = splitDevice(like);
  return dev ? dev + "::" + bare : bare;
}

function rowOf(title: string): Instance | undefined {
  return queryClient.getQueryData<Instance[]>(["instances"])?.find((r) => r.title === title);
}

/** The computer a remote session lives on, as a person knows it. */
function computerOf(title: string): string {
  const [dev] = splitDevice(title);
  if (!dev) return "";
  const row = rowOf(title) as (Instance & { device_label?: string }) | undefined;
  return row?.device_label || dev;
}

/** Why the server refused, in plain words; null for a fault that is not a
 * refusal (the server or the link broke: an error card says so). */
function refusalWords(err: unknown, title: string, want: string): string | null {
  if (!(err instanceof ApiError)) return null;
  const where = computerOf(title);
  const body = (err.body || {}) as Record<string, unknown>;
  if (err.status === 409 && typeof body.session === "string")
    return where ? `${where} already has a session named “${want}”.` : `Another session is already named “${want}”.`;
  if (err.status === 502 && where)
    return `${where} is not connected, so its session can't be renamed from here. Rename it on ${where}.`;
  if (err.status === 404) return "That session is gone, so it can't be renamed.";
  if (err.status >= 400 && err.status < 500) {
    const why = String(err.message || "").replace(/[.\s]+$/, "");
    return why ? `Couldn't rename it to “${want}”: ${why}.` : `Couldn't rename it to “${want}”.`;
  }
  return null;
}

/** Rename session `title` to `name` (trimmed) — every rename surface's door
 * (the Rename dialog, the rail row's in-place edit, the Overview frame's bar,
 * the top box). It may be a session on another computer (`<device>::<title>`):
 * the link carries the rename to that computer, which renames it there.
 *
 * The new name shows at once, everywhere the session's name shows, as a
 * label over its old title in this window only (never saved, never sent).
 * Everything this window sends for the session still goes to the title the
 * server knows it by until the server answers, then moveSessionTitle moves
 * it all to the new title in one go (the server forwards a request for the
 * old title that lands later). A refusal puts the old name back and says
 * why; what the browser can judge (an invalid name, one taken on that
 * computer) is refused before anything is sent.
 *
 * `plain` is what the session shows with no old rename over it: typing that
 * back, or the title, while an old rename (alias) shows just drops the
 * alias. A blank or unchanged name does nothing. Resolves to the session's
 * title afterwards ("" when nothing was renamed).
 *
 * `undo`: the toast carries Undo, which renames it back (the top box's
 * "rename usage-report to usage-sql" renames at once, judge 7 daily 1). */
export async function renameSession(title: string, name: string, opts: { plain?: string; undo?: boolean; spot?: FocusSpot | null } = {}): Promise<string> {
  const next = String(name || "").trim();
  if (!title || !next) return "";
  const shown = () => useUi.getState().aliases;
  const running = flights.get(title);
  if (running) {
    // Renamed again before the server answered: shows now, sent next.
    running.latest = next;
    useUi.setState({ aliases: { ...shown(), [title]: next } });
    return running.done;
  }
  const ui = useUi.getState();
  const bare = splitDevice(title)[1];
  if (ui.aliases[title] && (next === bare || next === opts.plain)) {
    ui.setAlias(title, "");
    toast(`Renamed to “${next}”`);
    return title;
  }
  if (next === bare) return "";
  const why = renameRefusal(title, next);
  if (why) {
    toast(why, { error: true });
    return "";
  }
  // Where the keyboard is on this session: the rail row or Overview line
  // whose name was edited has it now; the Rename dialog hands it back (to
  // the terminal, say) only as it closes, so look again after the answer.
  // `opts.spot`: where the keyboard was before a dialog took it (the Rename
  // dialog's opener) — the session.renamed event often remounts the row
  // before the answer, and by then nothing of it has the keyboard to find.
  let spot = opts.spot || focusSpot(title);
  const before = ui.aliases[title];
  useUi.setState({ aliases: { ...shown(), [title]: next } });
  const flight: Flight = { latest: next, done: Promise.resolve("") };
  flights.set(title, flight);
  flight.done = (async () => {
    let cur = title;
    let want = next;
    let failure: unknown = null;
    try {
      for (;;) {
        failure = null;
        let now = cur;
        try {
          const r = await instApi<RenameAnswer>(cur, "/rename", { json: { to: want } });
          if (r && !r.unchanged && typeof r.title === "string" && r.title) now = onSameComputer(cur, r.title);
        } catch (err) {
          failure = err;
        }
        if (now !== cur) {
          // The `session.renamed` event may have landed first and remounted
          // everything under `now`: look under both names. Nothing of the
          // session's has the keyboard (a menu opened the dialog and is
          // gone): the selected session's own terminal, if focus is lost.
          const sel = useUi.getState().focused;
          spot = spot || focusSpot(cur) || focusSpot(now) || (sel === cur || sel === now ? PANE_TERMINAL : null);
          moveSessionTitle(cur, now);
          // The row, pane and line remount under the new title: the
          // keyboard follows instead of falling to the page.
          keepFocusAcrossRename(spot, now);
          spot = null;
          cur = now;
        }
        const latest = flight.latest;
        if (latest === want) break;
        want = latest;
        if (want === splitDevice(cur)[1]) {
          failure = null;
          break;
        }
      }
    } finally {
      for (const [k, f] of flights) if (f === flight) flights.delete(k);
    }
    // The label: gone once the title is the name; the old one back after a
    // refusal of the first rename.
    const label = shown()[cur];
    if (label !== undefined && (cur !== title || label !== before)) {
      const aliases = { ...shown() };
      if (cur === title && before) aliases[title] = before;
      else delete aliases[cur];
      useUi.setState({ aliases });
    }
    if (failure) {
      const words = refusalWords(failure, cur, want);
      if (words !== null) toast(words, { error: true });
      else errorPop("Rename failed", errMsg(failure));
    }
    if (cur === title) return "";
    const nowName = splitDevice(cur)[1];
    if (failure) {
      // An earlier name of a chain went through; the last did not.
    } else if (opts.undo)
      toast(`Renamed to “${nowName}”`, {
        action: { label: "Undo", onClick: () => void renameSession(cur, bare), ariaLabel: `Undo renaming “${bare}” to “${nowName}”` },
      });
    else toast(`Renamed to “${nowName}”`);
    void refreshInstances();
    return cur;
  })();
  return flight.done;
}
