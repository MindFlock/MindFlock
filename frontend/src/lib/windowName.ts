/** What a session is CALLED, resolved the one way the sidebar resolves it.
 *
 * THE BUG THIS ENDS. A desktop notification named its session by the raw title
 * off the event envelope — `shortcut-21431`, `sitecheck-bot7-copy-copy` — while
 * the window it was about had been renamed, or was labelled by the pipeline as
 * `(tix) add-dark-mode/sc-12345`. A push telling you to go and look at a session
 * that does not appear to exist under that name is worse than no push: the one
 * thing it has to get right is which window it means.
 *
 * So the notification asks the app rather than re-deriving the answer. There is
 * exactly one rule, and this is it:
 *
 *   1. the rename, if there is one (`mf_aliases`, the same map `displayName`
 *      and every React surface read);
 *   2. otherwise the pipeline label the sidebar shows — `sessionLabel`, which
 *      needs the session's branch and therefore needs the instances snapshot;
 *   3. otherwise the raw title, which is what a hand-made session is called.
 *
 * Published on `window.mindflock` (the extension API) because the caller that
 * needs it most is not React: `static/addons/notify.js` is a plain script and
 * cannot import any of this. It feature-detects, so an older addon file, or a
 * page where the bridge has not been installed yet, keeps working.
 */

import { isVerifySession } from "../components/dialogs/verifySession";
import { orderedInstances } from "../components/sidebar/ordering";
import type { Instance } from "../api/types";
import { sessionLabel } from "./sessionLabel";
import { useUi } from "../state/store";
// A cycle (sessionActions names windows through this module), safe because
// neither side calls the other while loading: openSession runs on a click.
import { MAX_TITLE_LEN, selectSession } from "./sessionActions";
import { renamedTo } from "./renameHold";

/** A row in the `/api/instances` snapshot, as much of it as naming needs. */
interface Named {
  title?: string;
  /** Set only on a proxied row, where `title` is `<device>::<title>`: the
   * session's own name on the machine it lives on — and the name that machine's
   * events arrive under. Matched as well as `title` so a notification about a
   * remote session is named like its row rather than falling through to raw. */
  display_title?: string;
  branch?: string;
}

function snapshot(): Named[] {
  // `globalThis`, not `window`: in a browser they are the same object, and the
  // unit tests run in the node environment this file must not require.
  const w = globalThis as unknown as { mindflock?: { sessions?: () => unknown[] } };
  try {
    const list = w.mindflock?.sessions?.();
    return Array.isArray(list) ? (list as Named[]) : [];
  } catch {
    return [];
  }
}

/** The session's display name — its rename, else its sidebar label, else the
 * raw title. Never throws and never returns "": callers put this in front of
 * a user. */
export function windowName(title: string): string {
  let raw = String(title || "");
  if (!raw) return "";
  let alias = useUi.getState().aliases[raw];
  if (alias) return alias;
  const list = snapshot();
  // Its own title first: "acme-api" is this computer's session even when
  // mac-mini's row (display_title "acme-api") comes first in the list.
  let inst = list.find((i) => i && i.title === raw) || list.find((i) => i && i.display_title === raw);
  if (!inst) {
    // An event about a session renamed a moment ago still names the old
    // title: name it as the session is called now.
    const now = renamedTo(raw);
    if (now !== raw) {
      raw = now;
      alias = useUi.getState().aliases[raw];
      if (alias) return alias;
      inst = list.find((i) => i && i.title === raw);
    }
  }
  if (!inst) return raw;
  // `display_title` for a proxied row: `sessionLabel` is documented to take the
  // device-stripped title, and "<device>::sc-12345" matches none of its shapes.
  return sessionLabel(inst.display_title || inst.title || raw, inst.branch || "").text || raw;
}

/** The session's SLOT NUMBER in the sidebar — "1"…"9", or "" when the row
 * shows none (tenth row onward, or not currently listed).
 *
 * The rail's numbers are how people locate a window ("[3] finished" → glance
 * at row 3), so a notification carrying one must show THE number the rail
 * shows right now. The rail publishes its rendered row order (railOrder in
 * the store: sessions AND window rows, drag order, device grouping, collapse
 * and filter applied), so the number is read from that — never re-derived,
 * which is how this resolver used to drift (it knew nothing of window rows
 * or collapsed device groups). Until the sidebar's first render publishes it,
 * fall back to the old approximation: verify sessions excluded, saved order,
 * filter, local rows first.
 */
export function slotNumber(title: string): string {
  const raw = String(title || "");
  if (!raw) return "";
  try {
    const ui = useUi.getState();
    const rail = ui.railOrder;
    if (rail.length) {
      let idx = rail.indexOf(raw);
      if (idx < 0) {
        // Events name a session by display_title as often as by title; the
        // rail is keyed by raw title, so resolve through the snapshot.
        const inst = (snapshot() as Instance[]).find(
          (i) => i && (i as { display_title?: string }).display_title === raw
        );
        if (inst) idx = rail.indexOf(inst.title);
      }
      return idx >= 0 && idx < 9 ? String(idx + 1) : "";
    }
    const listed = (snapshot() as Instance[]).filter((i) => i && !isVerifySession(i) && !i.quiet);
    const { rows } = orderedInstances(listed, ui.order);
    const local = rows.filter((i) => !(i as { device?: string }).device);
    const remote = rows.filter((i) => (i as { device?: string }).device);
    const idx = [...local, ...remote].findIndex(
      (i) => i.title === raw || (i as { display_title?: string }).display_title === raw
    );
    return idx >= 0 && idx < 9 ? String(idx + 1) : "";
  } catch {
    return "";
  }
}

/** `<device>::<title>` → `[device, title]`; a session of this computer's
 * → `["", title]`. The first `::` splits, as the server's does. */
export function splitDevice(title: string): [string, string] {
  const t = String(title || "");
  const at = t.indexOf("::");
  return at > 0 ? [t.slice(0, at), t.slice(at + 2)] : ["", t];
}

/** The session already CALLED `name` — by its title or by what it shows
 * (`windowName`) — other than `title` itself; "" when the name is free.
 *
 * Names are unique on one computer, so only sessions on the same computer as
 * `title` count: this computer's for one of its own (and for a new session,
 * `title` ""), that computer's for a session on another (`<device>::…`).
 * The same name on two computers is fine. Exact match, as typed. The server
 * of that computer has the last word (core/rename._taken_by): it refuses
 * with a 409 this check merely gets ahead of. */
export function nameTakenBy(title: string, name: string): string {
  const n = String(name || "").trim();
  if (!n) return "";
  const [dev] = splitDevice(title);
  for (const i of snapshot()) {
    const t = i?.title;
    if (!t || t === title) continue;
    const idev = (i as { device?: string }).device || "";
    if (idev !== dev) continue;
    const bare = idev ? i.display_title || splitDevice(t)[1] : t;
    if (n === bare || n === windowName(t)) return t;
  }
  return "";
}

/** Why `name` cannot be a session's name — the server's rules
 * (core/rename.title_error) in plain words; "" when it can. */
export function titleError(name: string): string {
  const n = String(name || "");
  if (!n.trim()) return "A session name cannot be empty.";
  if (n.length > MAX_TITLE_LEN) return "A session name can be at most " + MAX_TITLE_LEN + " characters.";
  if (/[/\\]/.test(n)) return "A session name cannot contain / or \\.";
  if (n.includes("::")) return "A session name cannot contain ::.";
  // eslint-disable-next-line no-control-regex
  if (/[\u0000-\u001f\u007f]/.test(n)) return "A session name cannot contain control characters.";
  if (/^\.+$/.test(n)) return "A session name cannot be only dots.";
  return "";
}

/** Why session `title` cannot be renamed to `name` (trimmed), said before
 * anything is sent: a name no session can have, or one another session on
 * the same computer has. "" when the browser sees no reason. */
export function renameRefusal(title: string, name: string): string {
  const n = String(name || "").trim();
  const bad = titleError(n);
  if (bad) return bad;
  if (!nameTakenBy(title, n)) return "";
  const [dev] = splitDevice(title);
  if (!dev) return "Another session is already named “" + n + "”.";
  const row = snapshot().find((i) => i?.title === title) as { device_label?: string } | undefined;
  return (row?.device_label || dev) + " already has a session named “" + n + "”.";
}

/** The computer `title` lives on, as a person knows it: "" for this one. */
export function computerName(title: string): string {
  const raw = String(title || "");
  const [dev] = splitDevice(raw);
  if (!dev) return "";
  const row = snapshot().find((i) => i?.title === raw) as { device_label?: string } | undefined;
  return row?.device_label || dev;
}

/** Whether another session on a different computer is called what `title`
 * is called: the name alone does not say which one is meant. */
export function nameIsShared(title: string): boolean {
  const raw = String(title || "");
  if (!raw) return false;
  const name = windowName(raw);
  const [dev] = splitDevice(raw);
  for (const i of snapshot()) {
    const t = i?.title;
    if (!t || t === raw) continue;
    if (((i as { device?: string }).device || "") === dev) continue;
    if (windowName(t) === name) return true;
  }
  return false;
}

/** The session's name, with its computer beside it when another computer
 * has a session of that name too ("acme-api on mac-mini", "acme-api on this
 * computer"); the plain name otherwise. For every place that shows a
 * session's name without its computer's heading in sight: top box results,
 * notifications, Needs you, toasts, window titles. */
export function nameWithComputer(title: string): string {
  const name = windowName(title);
  if (!name || !nameIsShared(title)) return name;
  const where = computerName(title);
  return name + (where ? " on " + where : " on this computer");
}

/** Publish on the extension API, next to `mf.toast` — the name and slot a
 * notification shows, and what clicking it opens. `core/events.js` creates
 * `window.mindflock` before the bundle runs, so this only ever adds a key. */
export function publishWindowName() {
  const w = globalThis as unknown as { mindflock?: Record<string, unknown> };
  w.mindflock = w.mindflock || {};
  // The name a notification leads with: with its computer when another
  // computer has a session of that name (notify.js is its one reader).
  w.mindflock.displayName = nameWithComputer;
  w.mindflock.slotNumber = slotNumber;
  w.mindflock.openSession = openSession;
  // Needs you at a session's card: where a notification about something
  // that has a card lands (SPEC §6.6). The same call as
  // lib/desktopNotify openNeedsYouAt, written here to avoid an import loop.
  w.mindflock.openNeedsYou = (title: string) => useUi.getState().openDecisions(title ? { target: title } : {});
}

/** Bring a session up, by the raw title an event carries: what a click on
 * the notify addon's browser notification does (the desktop app's own
 * notification click does the same — lib/desktopNotify openNotifyTarget). */
export function openSession(title: string): void {
  if (!title) return;
  selectSession(title, { noKeyboard: true });
}
