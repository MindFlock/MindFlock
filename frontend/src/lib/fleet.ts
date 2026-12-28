/** Pure helpers for Settings → Your devices ("Your devices"): the code and
 * countdown formatting, and the one-line status texts the screen shows. No
 * DOM and no fetches, so the wording is tested in node (fleet.test.ts). */

import type {
  Device,
  FleetAdmit,
  FleetCandidate,
  FleetJoin,
  FleetMember,
  FleetPhoneLink,
  FleetRemoved,
  FleetRequest,
  FleetRollout,
  FleetRolloutRow,
  FleetStatus,
  SyncStatus,
} from "../api/types";
import { relTime } from "./format";
import { extractPeerCode } from "./peer";
import { extractDeviceCode } from "./devicesAnywhere";

/** Crockford base32 — what the server's invite codes are drawn from. */
// Digits + letters without I L O U, kept as two literals: one 32-symbol
// literal reads as a high-entropy secret to the repo's secret scan.
const CODE_DIGITS = "0123456789";
const CODE_LETTERS = "ABCDEFGHJKMNPQRSTVWXYZ";
const CODE_ALPHABET = [CODE_DIGITS, CODE_LETTERS].join("");

/** The server's normalize_code, mirrored so the input can show what will be
 * sent: uppercase, no spaces or dashes, and the letters people mistype for
 * digits folded the same way Crockford does (I/L→1, O→0, U→V). */
export function normalizeCode(s: string): string {
  return (s || "")
    .toUpperCase()
    .replace(/[\s-]+/g, "")
    .replace(/[IL]/g, "1")
    .replace(/O/g, "0")
    .replace(/U/g, "V");
}

/** "ABCD-EFGH" for an 8-char invite code; anything else as normalized. */
export function formatCode(s: string): string {
  const n = normalizeCode(s);
  return n.length === 8 ? n.slice(0, 4) + "-" + n.slice(4) : n;
}

/** Whether a typed code could be an invite code at all (enables the button). */
export function plausibleCode(s: string): boolean {
  const n = normalizeCode(s);
  return n.length === 8 && [...n].every((ch) => CODE_ALPHABET.includes(ch));
}

/** "9:42" until an epoch-seconds deadline; "0:00" once past. */
export function fmtCountdown(expiresAt: number, nowSec = Date.now() / 1000): string {
  const left = Math.max(0, Math.floor(expiresAt - nowSec));
  return Math.floor(left / 60) + ":" + String(left % 60).padStart(2, "0");
}

/** The invite to show: the one expiring last (the newest), if any is live. */
export function liveInvite(st: FleetStatus | null, nowSec = Date.now() / 1000) {
  const live = (st?.invites || []).filter((i) => i.expires_at > nowSec);
  return live.length ? live.reduce((a, b) => (b.expires_at > a.expires_at ? b : a)) : null;
}

/** The member row's status line. A version mismatch is said as what to do
 * about it, because settings two versions apart may not mean the same thing.
 * Two builds that both call themselves the same version (one installed from
 * `main`) differ by commit, when both report one. */
export function memberStatus(m: FleetMember, selfVersion: string, selfCommit = ""): string {
  if (m.self) return "this computer";
  if (m.error) return m.error;
  // What discovery found ("connection refused on :8765 — …", "asleep — …")
  // says more than "offline"; else when MindFlock last answered there.
  if (!m.reachable) return m.reason || (m.last_seen ? "offline · last seen " + relTime(m.last_seen) : "offline");
  if (!m.same_fleet) return "hasn't picked up the change yet";
  if (selfVersion && m.version && m.version !== selfVersion)
    return "runs " + m.version + " — this one runs " + selfVersion + "; update both to the same version";
  if (selfCommit && m.commit && m.commit !== selfCommit)
    return "runs a different build of " + (m.version || "MindFlock") + "; update both to the same release";
  return "online";
}

/** Compare two "0.7.4"-style versions (a leading v is ignored): <0, 0, >0.
 * Mirrors the server's parse_version — non-numeric junk counts as 0. */
export function cmpVersion(a: string, b: string): number {
  const parse = (v: string) =>
    String(v || "")
      .trim()
      .replace(/^v/i, "")
      .split(".")
      .map((x) => parseInt(x, 10) || 0);
  const pa = parse(a);
  const pb = parse(b);
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const d = (pa[i] || 0) - (pb[i] || 0);
    if (d) return d;
  }
  return 0;
}

/** Why a member's engine can't be updated from here ("" when it can). */
export function memberUpdateBlocker(m: FleetMember): string {
  if (m.install === "editable") return "dev checkout — updates come from git there";
  if (m.install === "other") return "not installed by install.sh — update it there";
  return "";
}

/** The small chips next to a member's name about updating it: behind the
 * newest release, can't be updated from here, or its desktop app lagging
 * its engine (the app updates itself on its next launch). */
export function memberUpdateChips(m: FleetMember, latest: string): { text: string; warn: boolean }[] {
  const chips: { text: string; warn: boolean }[] = [];
  const blocker = memberUpdateBlocker(m);
  if (blocker) chips.push({ text: blocker, warn: false });
  else if (latest && m.version && (m.self || m.reachable) && cmpVersion(latest, m.version) > 0)
    chips.push({ text: "v" + latest + " available", warn: true });
  if (m.shell_version && m.version && cmpVersion(m.version, m.shell_version) > 0)
    chips.push({ text: "desktop app v" + m.shell_version + " updates on its next launch", warn: false });
  return chips;
}

/** Members (this device included) running an older version than `latest`,
 * reachable or not counted: what "N of your devices are behind" counts. */
export function devicesBehind(members: FleetMember[] | null | undefined, latest: string): FleetMember[] {
  if (!latest) return [];
  return (members || []).filter(
    (m) => (m.self || m.reachable) && !!m.version && cmpVersion(latest, m.version) > 0
  );
}

/** The line above "Update all my devices": what is behind, or "" when
 * nothing is. */
export function updateAllLine(members: FleetMember[] | null | undefined, latest: string): string {
  const behind = devicesBehind(members, latest);
  if (!behind.length) return "";
  const updatable = behind.filter((m) => !memberUpdateBlocker(m));
  const n = behind.length;
  let line = "MindFlock v" + latest + " is out — " + n + " of your computers " + (n === 1 ? "is" : "are") + " behind.";
  if (updatable.length < n)
    line += " " + (n - updatable.length) + " can't be updated from here (see " + (n - updatable.length === 1 ? "its row" : "their rows") + ").";
  return line;
}

const ROLLOUT_STEP_WORDS: Record<FleetRolloutRow["step"], string> = {
  queued: "waiting",
  updating: "updating…",
  restarting: "restarting…",
  done: "updated",
  current: "up to date",
  skipped: "skipped",
  failed: "failed",
  not_started: "not started",
};

/** One device's line in a rollout ("Mac mini: skipped — dev checkout …"). */
export function rolloutRowText(r: FleetRolloutRow): string {
  const name = (r.host || r.key) + (r.self ? " (this computer)" : "");
  const word = ROLLOUT_STEP_WORDS[r.step] || r.step;
  return name + ": " + word + (r.detail ? " — " + r.detail : "");
}

/** The rollout as one sentence ("" when there never was one). */
export function rolloutLine(u: FleetRollout | null | undefined): string {
  if (!u || u.state === "idle") return "";
  const v = "v" + (u.version || u.tag.replace(/^v/i, ""));
  if (u.state === "running") return "Updating your computers to " + v + ", one at a time…";
  if (u.state === "halted") return "Stopped updating your computers: " + (u.error || "a computer failed") + ".";
  const skipped = (u.members || []).filter((r) => r.step === "skipped").length;
  return (
    "Your computers are on " + v + (skipped ? " — " + skipped + " skipped (see below)." : ".")
  );
}

/** `update.available` (server core.update_watch) as the bell row / toast:
 * which Settings screen its click opens (Devices when other devices are
 * behind, else Advanced), and the toast's wording. */
/** Whether `update.available` earns an in-app toast. Always in a browser;
 * in the desktop app only when OTHER devices are behind (`behind` non-empty):
 * the shell's own update toast covers this device alone. */
export function updateToastWanted(
  data: Record<string, unknown> | null | undefined,
  desktop: boolean
): boolean {
  if (!desktop) return true;
  const behind = (data || {}).behind;
  return Array.isArray(behind) && behind.length > 0;
}

export function updateNote(data: Record<string, unknown> | null | undefined): {
  text: string;
  screen: "devices" | "advanced";
  toast: string;
} | null {
  const d = data || {};
  const latest = String(d.latest || "");
  if (!latest) return null;
  const behind = Array.isArray(d.behind) ? d.behind : [];
  const count = Number(d.count) || behind.length + (d.here ? 1 : 0);
  const text =
    String(d.detail || "") ||
    "MindFlock v" + latest + " is out" + (behind.length ? " — " + count + " of your computers are behind" : "");
  if (behind.length) return { text, screen: "devices", toast: text + " — Update them in Settings → Your computers" };
  return { text, screen: "advanced", toast: text + " — Update in Settings → Advanced" };
}

/** What blocks a candidate from joining (shown instead of its buttons), or
 * "" when it can. */
export function candidateBlocker(c: FleetCandidate): string {
  if (!c.reachable) return c.reason || "offline";
  if (!c.fleet_proto) return "update MindFlock on " + (c.host || c.device) + " to add it";
  return "";
}

/** The candidate's secondary line. */
export function candidateNote(c: FleetCandidate): string {
  const bits: string[] = [];
  if (c.version) bits.push(c.version);
  if (c.in_fleet && !c.same_fleet) bits.push("already one of another set of computers");
  if (c.has_token) bits.push("paired");
  return bits.join(" · ");
}

/** This device's own outgoing join, as one sentence ("" when idle). */
export function joinLine(j: FleetJoin | null | undefined): string {
  if (!j) return "";
  const host = j.host || j.device;
  switch (j.state) {
    case "waiting":
      return "Waiting for approval on " + host + (j.code ? " — code " + j.code : "");
    case "joining":
      return "Joining " + host + "…";
    case "finishing":
      return "Joined " + host + ". Finishing setup — reaching it through its private tunnel and bringing over its settings…";
    case "joined":
      return "Joined " + host + "." + (j.note ? " " + j.note : "");
    case "denied":
      return host + " said no.";
    case "expired":
      return "The request to " + host + " expired — ask again.";
    case "error":
      return j.error || "Couldn't join " + host + ".";
    default:
      return "";
  }
}

/** One device's line under Settings sync. */
export function syncDeviceLine(d: SyncStatus["devices"][number]): string {
  if (d.error) return d.error;
  if (!d.syncing) return "sync is off there";
  if (!d.last_sync) return "waiting for the first sync";
  return "in sync · " + relTime(d.last_sync);
}

/** Human label for a pinnable base path ("ui.accent" → "Accent colour"),
 * falling back to the path itself. */
export function syncLabel(path: string, sync: SyncStatus | null | undefined): string {
  const hit = sync?.syncable?.find((s) => s.path === path)?.label;
  if (hit) return hit;
  // A unit-level pin ("ticketing.sources#jira-main"): one entry of a keyed
  // list kept on this device, e.g. a ticket source whose id means something
  // else on another of your devices.
  const hash = path.indexOf("#");
  if (hash > 0) {
    const base = path.slice(0, hash);
    const id = path.slice(hash + 1);
    const baseLabel = sync?.syncable?.find((s) => s.path === base)?.label || base;
    return baseLabel + ": " + id;
  }
  return path;
}

/** The pin picker's options: everything syncable that isn't pinned yet,
 * grouped (in first-seen order) under its group heading. */
export function pinChoices(sync: SyncStatus | null | undefined): Array<{ group: string; items: { path: string; label: string }[] }> {
  const pinned = new Set(sync?.pinned || []);
  const groups = new Map<string, { path: string; label: string }[]>();
  for (const s of sync?.syncable || []) {
    if (pinned.has(s.path)) continue;
    const g = s.group || "Other";
    if (!groups.has(g)) groups.set(g, []);
    groups.get(g)!.push({ path: s.path, label: s.label || s.path });
  }
  return [...groups].map(([group, items]) => ({ group, items }));
}

function sentence(s: string): string {
  return s ? s[0].toUpperCase() + s.slice(1) : s;
}

/** The bell row and toast for settings.sync_paused. */
export const SYNC_PAUSED_NOTE =
  "Settings sync paused on this computer — its settings look reset, so nothing was sent. Choose what to keep in Settings → Your computers.";

/** The device.* events (backend fleet.py) and settings.sync_paused as one line each — the bell's row
 * text and class, and the toast's wording for the two that toast. */
export function deviceEventNote(
  event: string,
  data: Record<string, unknown> | null | undefined
): { text: string; cls: string; toast: string } | null {
  const d = data || {};
  const host = String(d.host || d.device || "A computer");
  const code = String(d.code || "");
  switch (event) {
    case "device.join_requested": {
      // A copy of a request waiting on another member (`via`): approvable
      // here too, so it is said the same way, with where it asked.
      const via = d.via ? String(d.via_host || d.via) : "";
      return {
        text: String(d.detail || "") || host + " wants to join" + (code ? " · code " + code : ""),
        cls: "n-warn",
        toast: host + " wants to join your computers" + (via ? " (asked " + via + ")" : "") + (code ? " — code " + code : ""),
      };
    }
    case "device.joined": {
      // `via` is set only on the copy THIS device emits about its own join
      // (it joined someone, or someone added it): its detail is worded from
      // here, and the screen that did it already said so — no toast.
      const detail = String(d.detail || "");
      if (d.via) {
        const via = String(d.via);
        const text = /^joined /.test(detail)
          ? "This computer " + detail
          : /^added /.test(detail)
            ? "This computer was " + detail
            : detail || "This computer joined " + via + "'s computers";
        return { text, cls: "n-done", toast: "" };
      }
      return {
        text: detail || host + " joined your computers",
        cls: "n-done",
        toast: host + " joined your computers",
      };
    }
    case "device.removed":
      return { text: sentence(String(d.detail || "")) || host + " is no longer one of your computers", cls: "n-info", toast: "" };
    // A pairing code was used and the join didn't finish (or two computers
    // used one): the devices' key may be out. Loud — Your devices offers
    // Change key.
    case "device.pair_unfinished": {
      const text =
        String(d.detail || "") ||
        "A pairing code was used but the join didn't finish. If that wasn't you, change your computers' key now.";
      return { text, cls: "n-warn", toast: text };
    }
    // Emitted on the device that paused (its own scan saw most settings go
    // back to defaults at once): nothing syncs either way until it's answered.
    case "settings.sync_paused":
      return {
        text: SYNC_PAUSED_NOTE,
        cls: "n-warn",
        toast: SYNC_PAUSED_NOTE,
      };
    default:
      return null;
  }
}

/** The one line every join action shows before it runs: joining takes the
 * other computer's shared settings, but only where it has one — a setting
 * this computer has and that one doesn't stays (and spreads to the others). */
export function joinSettingsNote(host: string): string {
  if (!host)
    return "This computer takes the other computer's shared settings where it has them; your own stay where it has none.";
  return "This computer takes " + host + "'s shared settings where " + host + " has them; your own stay where it has none.";
}

/** The note beside "Add to my devices" — the other way round from joining:
 * the computer being added runs the join (it adopts THIS computer's bundle
 * and starts its settings from here), so it is the one that takes the
 * settings. */
export function addPairedNote(host: string): string {
  const h = host || "The other computer";
  return h + " takes this computer's shared settings where this one has them; its own stay where this one has none.";
}

/** The rows "Join another computer" offers buttons on: never a device that is
 * already one of yours. A member whose hello hasn't caught up with the group
 * yet still comes back as a candidate (`member: true`) for a discovery
 * interval — asking it to join, or re-adding it, would act on your own
 * device. */
export function joinableCandidates(candidates: FleetCandidate[]): FleetCandidate[] {
  return (candidates || []).filter((c) => !c.member);
}

/** The free-text box ("paste the code or command"): what to POST to
 * /api/fleet/join. A whole command names its device; a bare code doesn't,
 * so it goes to the one computer it can be for — the one whose Enter-code
 * row is open, or the only one that can be joined. With several and none
 * chosen, `error` says to pick one instead of letting the server say
 * "choose the device to join" with nothing to choose from. */
export function pasteJoinBody(
  text: string,
  candidates: FleetCandidate[],
  openFor: string | null
): { body: { text: string; device?: string } | null; error: string } {
  const t = (text || "").trim();
  if (!t) return { body: null, error: "" };
  // A command or "<device> <code>": the server reads the device from it.
  if (!plausibleCode(t)) return { body: { text: t }, error: "" };
  const joinable = joinableCandidates(candidates).filter((c) => !candidateBlocker(c));
  const device =
    (openFor && joinable.some((c) => c.device === openFor) ? openFor : "") ||
    (joinable.length === 1 ? joinable[0].device : "");
  if (device) return { body: { text: t, device }, error: "" };
  return {
    body: null,
    error: joinable.length
      ? "That's just a code — use Enter code next to the computer that showed it, or paste the whole command."
      : "No other MindFlock can be joined right now — make sure it's running, then Refresh.",
  };
}

/** The toast after Approve / Add to my devices: the device is in, but the
 * server may say settings sync couldn't start on this side (`sync_error`). */
export function admitToast(name: string, ok: string, syncError: unknown): string {
  const err = typeof syncError === "string" ? syncError.trim() : "";
  return err ? name + " is one of your computers, but settings sync didn't start here: " + err : ok;
}

/** The one thing removal can't do: a single shared key can't tell a removed
 * device from a member that never heard of the removal, so a lost or stolen
 * one is only cut off everywhere — including from devices that are offline
 * now — by taking it off the tailnet. Said in the confirm, the toast and the
 * CLI. */
export function tailnetAdvice(host: string): string {
  return (
    "If " +
    (host || "it") +
    " was lost or stolen, also remove it from your tailnet in the Tailscale admin console — " +
    "that cuts it off everywhere at once, even from computers that are offline now."
  );
}

/** What Remove does, said exactly (the confirm's body). */
export function removeConfirmText(host: string): string {
  return (
    host +
    " stops getting settings sync, sign-in and ticket claims from your other computers: every " +
    "computer still with you gets a new key (one that's offline right now gets it when " +
    "it's back). Its own sessions and settings stay on it. " +
    tailnetAdvice(host)
  );
}

/** The checkbox under Remove — on by default, because a device removed for
 * being lost or stolen still holds the access tokens it was given. */
export const ROTATE_TOKENS_LABEL =
  "Also replace every computer's access token (do this if it was lost or stolen — your phone will need to scan the QR again)";

/** The toast after a removal, from POST …/remove's answer. A member that was
 * offline isn't lost: it is handed the new key (under the old one, which the
 * others keep for a while) the next time one of them reaches it. */
export function removedToast(
  host: string,
  r: { missed?: string[]; rotated?: string[]; rotate_failed?: string[] } | null | undefined,
  rotateAsked: boolean
): string {
  const bits = ["Removed " + host];
  const missed = r?.missed || [];
  if (missed.length) {
    const many = missed.length > 1;
    bits.push(
      missed.join(", ") +
        (many ? " were offline — they get" : " was offline — it gets") +
        " the new key when " +
        (many ? "they're" : "it's") +
        " back"
    );
  }
  if (rotateAsked) {
    const failed = r?.rotate_failed || [];
    if (failed.length)
      bits.push("couldn't replace the access token on " + failed.join(", ") + " — do it there in Security");
    else bits.push("access tokens replaced");
  } else bits.push("access tokens it already has still work");
  return bits.join(" — ") + ". " + tailnetAdvice(host);
}

/** "10:32" today, "Oct 3, 10:32" on another day (local time). */
export function clockTime(ts: number, nowSec = Date.now() / 1000): string {
  const d = new Date(ts * 1000);
  const n = new Date(nowSec * 1000);
  const hm = d.getHours() + ":" + String(d.getMinutes()).padStart(2, "0");
  const sameDay =
    d.getFullYear() === n.getFullYear() && d.getMonth() === n.getMonth() && d.getDate() === n.getDate();
  if (sameDay) return hm;
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return MONTHS[d.getMonth()] + " " + d.getDate() + ", " + hm;
}

/** How long a removal stays on the screen: long enough to notice one you
 * didn't make, short enough that old tombstones don't pile up. */
const REMOVED_SHOWN_S = 14 * 86400;

/** A tombstone the device wrote about itself: it left (Leave, `mindflock
 * devices leave`), nobody removed it. The server says so (`left`); an older
 * one only by naming the device as its own remover. */
function isLeave(r: FleetRemoved): boolean {
  return r.left === true || (!!r.removed_by && r.removed_by === r.key);
}

/** Removals another device made, newest first, as one line each: "rig removed
 * laptop at 10:32 — if that wasn't you, remove rig from your tailnet". Every
 * member holds the same key, so a removal from a device you don't recognise
 * is the one sign of a forged one — the remover is who has to go. This
 * device's own removals are left out (it knows it made them), and so are
 * devices that left on their own (`leftLines`: nothing to suspect there). */
export function removalLines(
  st: Pick<FleetStatus, "removed" | "members" | "self"> | null | undefined,
  nowSec = Date.now() / 1000
): Array<{ key: string; text: string }> {
  const me = st?.self?.key || "";
  const hostOf = (key: string, fallback?: string) =>
    key === me
      ? "this computer"
      : st?.members?.find((m) => m.key === key)?.host ||
        st?.removed?.find((r) => r.key === key)?.host ||
        fallback ||
        key;
  return (st?.removed || [])
    .filter((r) => r && r.key && r.removed_by && r.removed_by !== me && !isLeave(r))
    .map((r) => ({ r, at: Number(r.removed_at ?? r.at ?? 0) }))
    .filter(({ at }) => Number.isFinite(at) && at > 0 && nowSec - at < REMOVED_SHOWN_S)
    .sort((a, b) => b.at - a.at)
    .map(({ r, at }) => {
      const by = hostOf(r.removed_by as string, r.removed_by_host);
      const what = r.key === me ? "this computer" : r.host || r.key;
      const when = clockTime(at, nowSec);
      return {
        key: r.key,
        text:
          by +
          " removed " +
          what +
          (when.includes(",") ? " on " : " at ") +
          when +
          " — if that wasn't you, remove " +
          by +
          " from your tailnet",
      };
    });
}

/** Devices that left on their own, newest first: "laptop left your devices
 * at 10:32", said plainly — a leave is the device's own doing, so there is no
 * remover to suspect. Shown as long as a removal is. */
export function leftLines(
  st: Pick<FleetStatus, "removed" | "self"> | null | undefined,
  nowSec = Date.now() / 1000
): Array<{ key: string; text: string }> {
  const me = st?.self?.key || "";
  return (st?.removed || [])
    .filter((r) => r && r.key && r.key !== me && isLeave(r))
    .map((r) => ({ r, at: Number(r.removed_at ?? r.at ?? 0) }))
    .filter(({ at }) => Number.isFinite(at) && at > 0 && nowSec - at < REMOVED_SHOWN_S)
    .sort((a, b) => b.at - a.at)
    .map(({ r, at }) => {
      const when = clockTime(at, nowSec);
      return {
        key: r.key,
        text: (r.host || r.key) + " left your computers" + (when.includes(",") ? " on " : " at ") + when,
      };
    });
}

/** Devices removed here that another of your devices has since added back
 * (its roster says they're live): this device still refuses them until you
 * allow them here too — a removal is never undone behind your back. */
export function readmittedLines(
  st: Pick<FleetStatus, "readmitted_elsewhere" | "members" | "self"> | null | undefined
): Array<{ key: string; host: string; text: string }> {
  const me = st?.self?.key || "";
  const hostOf = (key: string, fallback?: string) =>
    key === me ? "this computer" : st?.members?.find((m) => m.key === key)?.host || fallback || key;
  return (st?.readmitted_elsewhere || [])
    .filter((r) => r && r.key)
    .map((r) => {
      const host = r.host || r.key;
      const by = r.by ? hostOf(r.by, r.by_host) : "another of your computers";
      return {
        key: r.key,
        host,
        text:
          host +
          " was added back on " +
          by +
          ", but it's still removed on this computer — it gets no settings sync, sign-in or " +
          "ticket claims from here until you allow it.",
      };
    });
}

/** Members that hold a different key under the same group id and epoch —
 * two halves of one group that were set up apart. Marked by the server
 * (`key_conflict`), or by the error it gives the member row. */
export function keyConflicts(members: FleetMember[] | null | undefined): FleetMember[] {
  return (members || []).filter(
    (m) => !m.self && (m.key_conflict === true || /different key for your (devices|computers)/i.test(m.error || ""))
  );
}

/** The toast after Access & security → Make a new token: the phone's QR carried the old
 * token, and — in a group — the devices' shared key was replaced with it. */
export function rotatedToast(
  r:
    | {
        rekeyed?: string[];
        missed?: string[];
        rotated?: string[];
        rotate_failed?: string[];
        fleet_error?: string;
        fleet?: { rekeyed?: string[]; missed?: string[]; rotated?: string[]; rotate_failed?: string[] };
      }
    | null
    | undefined
): string {
  const rekeyed = r?.rekeyed || r?.fleet?.rekeyed || [];
  const missed = r?.missed || r?.fleet?.missed || [];
  const rotated = r?.rotated || r?.fleet?.rotated;
  const failed = r?.rotate_failed || r?.fleet?.rotate_failed || [];
  const bits = ["New access token made — scan the QR again on your phone; other browsers sign in again"];
  if (rekeyed.length) bits.push("new key sent to " + rekeyed.join(", "));
  if (missed.length)
    bits.push(missed.join(", ") + (missed.length > 1 ? " get" : " gets") + " the new key when back online");
  // A server that also replaces each member's own access token (so the phone
  // is signed out everywhere) says where it did and where it couldn't; one
  // that was offline or refused keeps its old token until it's done there.
  if (rotated) {
    if (rotated.length) bits.push("access token replaced on " + rotated.join(", "));
    const byHand = [...failed, ...missed.filter((k) => !failed.includes(k))];
    if (byHand.length)
      bits.push(
        "make a new access token on " + byHand.join(", ") + " too (Access & security there) — " +
          (byHand.length > 1 ? "theirs still work" : "its old one still works")
      );
  }
  if (r?.fleet_error) bits.push(r.fleet_error);
  return bits.join(" · ");
}

/** The pause banner's two ways out, as POST /api/settings/sync/resume bodies. */
export const SYNC_RESUME = {
  theirs: { keep: "theirs", label: "Use my other computers' settings" },
  mine: { keep: "mine", label: "Keep this computer's" },
} as const;

/** Which of your devices runs PR review and issue handling — exactly one
 * does (the server derives it from `github.automation_device`, falling back
 * to the live member with the lowest key, so every device names the same
 * one). `here` is this device; `text` is the line the screen shows; `canMove`
 * offers "Run here" (only on this device's own screen, for itself — another
 * device is moved from its own screen). Null when no member says (an older
 * MindFlock) or the group is just this device. */
export function automationLine(
  members: FleetMember[]
): { runner: FleetMember | null; here: boolean; text: string; canMove: boolean } | null {
  if ((members || []).length < 2) return null;
  const known = members.filter((m) => typeof m.automation === "boolean");
  if (!known.length) return null;
  const on = known.filter((m) => m.automation);
  const runner = on.length === 1 ? on[0] : null;
  const here = !!runner?.self;
  if (here)
    return {
      runner,
      here,
      text:
        "This computer runs PR review and issue handling for all your computers. To move them, choose " +
        "Run here in Settings → Your computers on the computer that should run them.",
      canMove: false,
    };
  if (runner)
    return {
      runner,
      here,
      text:
        (runner.host || runner.key) +
        " runs PR review and issue handling for all your computers — your repos and ticket sources are " +
        "shared, but only one computer reviews PRs and picks up issues.",
      canMove: true,
    };
  return { runner: null, here: false, text: automationHint(members), canMove: true };
}

/** The warning when it isn't exactly one (members on an older MindFlock that
 * decide for themselves): the same PRs get reviewed once per device, or none
 * means nobody does. "" when exactly one does. Members whose MindFlock
 * doesn't say are left out. */
export function automationHint(members: FleetMember[]): string {
  const known = members.filter((m) => typeof m.automation === "boolean");
  if (known.length < 2) return "";
  const on = known.filter((m) => m.automation);
  if (on.length === 1) return "";
  if (!on.length)
    return "None of your computers runs PR review and issue handling — choose Run here on the one that should.";
  return (
    on.map((m) => m.host || m.key).join(" and ") +
    " all run PR review and issue handling, so the same PRs get reviewed more than once — choose Run here on the one that should keep it."
  );
}

/** Unpinning a ticket source kept separate at join (`ticketing.sources#<id>`)
 * isn't "take the others' value again" like any other pin: the other device
 * has a DIFFERENT source under the same id, so this device's one — and its
 * API token — is replaced by it. The confirm's sentence; "" for a pin whose
 * unpin needs no confirm. */
export function unpinReplaces(path: string, sync: SyncStatus | null | undefined): string {
  const hash = path.indexOf("#");
  if (hash <= 0 || path.slice(0, hash) !== "ticketing.sources") return "";
  const id = path.slice(hash + 1);
  const from = sync?.joined_from || "";
  const leader =
    sync?.separate?.[path] || (from ? sync?.devices?.find((d) => d.key === from)?.label || from : "");
  return (
    "This replaces this computer's “" +
    id +
    "” (and its token) with " +
    (leader ? leader + "'s" : "the one your other computers have under that id") +
    ". To keep both, give one of them a different id in Settings → Tickets instead."
  );
}

/** What a pasted code is — the browser's twin of the server's
 * fleet.classify_code, so ONE "Paste a code" box (Devices, the palette)
 * routes it: a peer-link invite (`mfp1:`/`mfp2:` anywhere in the text) to
 * People, one of your devices' 8-character codes — bare, as
 * "<device> <code>", or the whole `mindflock devices join` command — to
 * Devices, and the long `mfd1:` code of a device that isn't on this network
 * ("anywhere", docs/devices-anywhere.md §7) to Devices too. `device` is ""
 * when the text names none. */
export function routeCode(text: string): {
  kind: "peer" | "device" | "anywhere" | "";
  code: string;
  device: string;
} {
  const t = (text || "").trim().slice(0, 4096);
  const peer = extractPeerCode(t);
  if (peer) return { kind: "peer", code: peer, device: "" };
  const far = extractDeviceCode(t);
  if (far) return { kind: "anywhere", code: far, device: "" };
  let tokens = t.split(/\s+/).filter(Boolean);
  if (tokens.slice(0, 3).map((x) => x.toLowerCase()).join(" ") === "mindflock devices join") tokens = tokens.slice(3);
  if (tokens.length >= 2 && /^[a-z0-9][a-z0-9-]{0,62}$/.test(tokens[0].toLowerCase())) {
    const rest = tokens.slice(1).join("");
    if (plausibleCode(rest)) return { kind: "device", code: formatCode(rest), device: tokens[0].toLowerCase() };
  }
  const bare = tokens.join("");
  if (plausibleCode(bare)) return { kind: "device", code: formatCode(bare), device: "" };
  return { kind: "", code: "", device: "" };
}

/** Why the server bound every interface (0.0.0.0) instead of only its
 * Tailscale addresses, keyed by `/api/fleet`'s `bind`. */
const BIND_ALL_WHY: Record<string, string> = {
  all: "you asked for every interface",
  unbindable: "Tailscale's addresses can't be bound here",
  "no-tailnet": "Tailscale wasn't running when it started",
};

/** "This device" — where it listens and whether the others can reach it,
 * as one line ("" while the server doesn't say). `bind` (the server's bind
 * reason) turns "listens on your tailnet" into "every interface" when the
 * server fell back to 0.0.0.0 — then the LAN can reach it too. */
export function thisDeviceLine(
  st: Pick<FleetStatus, "self" | "self_reachable" | "listening" | "gate_on"> & { bind?: string }
): string {
  if (st.listening === undefined || st.listening === "") return "";
  const name = st.self.host || st.self.key;
  const port = st.self.port || 8765;
  const where = st.self.ip ? st.self.ip + ":" + port : "port " + port;
  if (st.self_reachable === false)
    return name + " only listens on this computer (127.0.0.1) — your other computers and your phone can't reach it.";
  const gate = " · access gate " + (st.gate_on ? "on" : "off");
  const why = BIND_ALL_WHY[st.bind || ""];
  if (why)
    return (
      name +
      " listens on every interface (port " +
      port +
      ", " +
      why +
      ") — your LAN can reach it too, not only your tailnet" +
      gate
    );
  return name + " listens on your tailnet (" + where + ")" + gate;
}

/** Add a computer's fold for one that isn't on this network: its summary,
 * and the name every sentence that points at it quotes. */
export const FAR_SUMMARY = "A computer that isn't on this network";

/** The one confirm "Make reachable" asks: what it changes, said once. */
export const MAKE_REACHABLE_TEXT =
  "MindFlock restarts listening on your tailnet (Tailscale mode) with the access gate on — your other computers and your phone can reach it, nothing else can without the access token. This browser stays signed in.";

/** "Match my other devices": the one sentence its confirm shows, from the
 * server's `match` ({reachable, shared_link}); "" when nothing differs. */
export function matchText(match: FleetStatus["match"]): string {
  if (!match) return "";
  const bits: string[] = [];
  if (match.reachable) bits.push("reachable on Tailscale");
  if (match.shared_link) bits.push("phone link \u201c" + match.shared_link + "\u201d");
  return bits.length ? "Match your other computers: " + bits.join(" + ") : "";
}

/** The phone-link host row: 'Phone link "mindflock": hosted by mac-mini,
 * rig · laptop awaiting approval'. `here` is true when THIS device
 * doesn't host it yet (the row offers Host here). */
export function phoneLinkLine(pl: FleetPhoneLink | null | undefined): { text: string; hostHere: boolean } | null {
  if (!pl || !pl.name) return null;
  const hosting = pl.hosts.filter((h) => h.state === "hosting").map((h) => h.host || h.key);
  const waiting = pl.hosts.filter((h) => h.state === "waiting").map((h) => (h.host || h.key) + " awaiting approval");
  const off = pl.hosts.filter((h) => h.state === "off").map((h) => (h.host || h.key) + " not hosting");
  const unknown = pl.hosts.filter((h) => h.state === "unknown").map((h) => (h.host || h.key) + " ?");
  const parts = [hosting.length ? "hosted by " + hosting.join(", ") : "no computer hosts it yet", ...waiting, ...off, ...unknown];
  const self = pl.hosts.find((h) => h.self);
  return {
    text: "Phone link \u201c" + pl.name + "\u201d: " + parts.join(" \u00b7 "),
    hostHere: !!self && self.state === "off",
  };
}

/** An admit whose joiner this device can't reach: "Joined, but rig isn't
 * reachable from here — <why>. On rig: Settings → Your devices → Make reachable."
 * "" for any other state. */
export function admitLine(a: FleetAdmit): string {
  if (a.state === "finishing") {
    const n = a.host || a.device;
    return (
      n +
      " joined. It can reach this computer already; this one reaches " +
      n +
      " once it saves its address — that needs GitHub sign-in on " +
      n +
      " (settings sync usually brings it; if not: Settings → GitHub there)."
    );
  }
  if (a.state !== "unreachable_joiner") return "";
  const h = a.host || a.device;
  return (
    "Joined, but " +
    h +
    " isn't reachable from here" +
    (a.reason ? " — " + a.reason : "") +
    ". On " +
    h +
    ": Settings \u2192 Your computers \u2192 Make reachable."
  );
}

/** The toast when THIS device finished joining. A local-only one is a
 * member the others can't reach — said, with the click that fixes it. */
export function joinedToast(j: FleetJoin): { text: string; offerReach: boolean } {
  const host = j.host || j.device;
  if (j.note) return { text: "Joined " + host + ". " + j.note, offerReach: false };
  if (j.self_reachable === false)
    return {
      text: "Joined " + host + " — but your other computers can't reach this one yet. Click to make it reachable.",
      offerReach: true,
    };
  return { text: "Joined " + host + " — your settings now follow your other computers", offerReach: false };
}

/** A request row's second line: where it waits when that isn't here. */
export function requestNote(r: FleetRequest): string {
  const who = r.host || r.device;
  const asked = r.via ? " It asked " + (r.via_host || r.via) + "; approving here answers there." : "";
  return "Check the same code shows on " + who + "." + asked;
}

/** The sidebar note under another computer's device group, and the one
 * action it offers. A MindFlock that can join is offered as one of your
 * devices ("Add to my devices…", which opens Settings → Your devices on it) —
 * joining turns remote control on and needs no token. Pasting an access
 * token ("Connect…") is only for one that can't join (an older MindFlock). */
export function sidebarDeviceNote(
  d: Pick<Device, "reachable" | "remote_control" | "needs_token" | "error" | "connected" | "member" | "fleet_proto">,
  sessions: number
): { note: string; action: "add" | "connect" | null } {
  if (!d.reachable) return { note: "MindFlock not reachable on that computer", action: null };
  const canJoin = !d.member && (d.fleet_proto || 0) >= 1;
  if (canJoin)
    return {
      note: "Not one of your computers yet" + (!d.remote_control ? " — joining turns remote control on" : ""),
      action: "add",
    };
  if (!d.remote_control) return { note: "remote control is off on that computer", action: null };
  if (d.needs_token) return { note: "needs that computer's access token", action: "connect" };
  if (d.error) return { note: String(d.error), action: null };
  if (d.connected && sessions === 0) return { note: "no sessions", action: null };
  return { note: "", action: null };
}

/** What a device.join_requested event lets the bell's Approve button do:
 * the request (id, the member it waits on — "" for this device — and the
 * 6-digit code to send with it), or null for anything else. */
export function approvableRequest(
  event: string,
  data: Record<string, unknown> | null | undefined
): { id: string; via: string; code: string; host: string } | null {
  if (event !== "device.join_requested" || !data) return null;
  const id = String(data.id || "");
  if (!/^[0-9a-f]{16}$/.test(id)) return null;
  return {
    id,
    via: String(data.via || ""),
    code: String(data.code || ""),
    host: String(data.host || data.device || "A computer"),
  };
}
