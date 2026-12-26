/** Add a computer · Join your flock (SPEC §13.1.2, §10.1; T-145): the words
 * and the pure decisions both screens share, kept here so vitest covers them.
 *
 * The code is the existing own-computer code (backend core/fleet: 8
 * characters, 10 minutes, once, guessing limited). The page never logs it,
 * never puts it in a URL, and never sends someone's peer invite (mfp1:/mfp2:)
 * where an own-computer code goes: `codeKind` sorts a pasted code first, and
 * the server sorts it again (POST /api/fleet/join → 400 `peer`). */

import type { FleetAdmit, FleetCandidate, FleetStatus } from "../api/types";

/** What came along with a join (backend core/join_flock.clean_along). */
export interface Along {
  projects: number;
  routes: number;
  agent: string;
}

// --- The words (SPEC §13.1.2, §10.1, exact copy) -----------------------------

export const ADD_TITLE = "Add a computer";
export const GOOD_FOR = "Good for 10 minutes";
export const WAITING = "Waiting for the other computer…";
export const NOT_INSTALLED = "Not installed there yet? This installs MindFlock and joins:";
export const TAKES_QUESTION = "Can it take sessions when this computer runs short of memory or CPU?";
export const TAKES_LATER = "You can change this in Settings › Your computers.";
export const JOIN_TITLE = "Join your flock";
export const JOIN_LEAD = "Your projects, routes and settings come along from your other computer.";
export const JOIN_HINT = "Find the code on your other computer: Settings › Your computers › Add a computer.";
export const LOGINS_STAY = "A browser opens. Logins never travel between computers, so each one signs in once.";
export const PEER_NOT_COMPUTER =
  "That's an invite from another person. It links you to them (People), not to your computers.";
export const NOT_A_CODE = "That isn't a code from your computers. They look like 4F7K-92QD.";

/** The line under the code box: "On the other computer, open MindFlock and
 * choose Join your flock, or run" + the command. */
export function joinCommand(code: string): string {
  return "mindflock join " + code;
}

// --- A typed code ------------------------------------------------------------

/** Crockford base32 as the server reads it: I/L→1, O→0, U→V, no dashes. */
const ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";

export function normalizeCode(text: string): string {
  return text
    .replace(/[\s-]+/g, "")
    .toUpperCase()
    .replace(/[IL]/g, "1")
    .replace(/O/g, "0")
    .replace(/U/g, "V");
}

/** The field as the person types it: `4F7K-92QD`, the dash put in for them. */
export function formatTyped(text: string): string {
  const n = normalizeCode(text)
    .split("")
    .filter((c) => ALPHABET.includes(c))
    .join("")
    .slice(0, 8);
  return n.length > 4 ? n.slice(0, 4) + "-" + n.slice(4) : n;
}

/** What a pasted code is: one of your computers' (`device`), someone's peer
 * invite (`peer`: never sent as an own-computer code), or not a code yet. */
export function codeKind(text: string): "device" | "peer" | "" {
  if (/mfp[12]:[a-z2-7]+-[a-z2-7]{4}/i.test(text)) return "peer";
  const words = text.trim().split(/\s+/);
  // The whole command pasted ("mindflock join 4F7K-92QD"): the code is last.
  const last = words.length > 1 ? words[words.length - 1] : text;
  const n = normalizeCode(last);
  return n.length === 8 && [...n].every((c) => ALPHABET.includes(c)) ? "device" : "";
}

/** The code to send from what was typed or pasted ("" when it isn't one). */
export function codeToSend(text: string): string {
  if (codeKind(text) !== "device") return "";
  const words = text.trim().split(/\s+/);
  return formatTyped(words.length > 1 ? words[words.length - 1] : text);
}

/** A server's refusal as the one line under the field: a sentence, capital
 * first and a full stop at the end. */
export function errorLine(message: string): string {
  const t = message.trim().replace(/\s+—\s+/g, ". ");
  if (!t) return "That didn't work. Check the code and try it again.";
  const s = t.charAt(0).toUpperCase() + t.slice(1);
  return /[.!?]$/.test(s) ? s : s + ".";
}

// --- What came along ---------------------------------------------------------

function n(count: number, word: string): string {
  return count + " " + word + (count === 1 ? "" : "s");
}

/** "3 projects, 4 routes and your settings came along." A part with nothing
 * in it is left out (the backend's join_flock.came_along says the same). */
/** When the join stands but settings sync didn't start: nothing has come
 * along, so nothing says it has (backend join_flock.NOT_YET). */
export const NOT_YET = "Your projects, routes and settings haven't come along yet: press Sync now in Settings › Your computers.";

export function cameAlong(along: Along | null | undefined, synced = true): string {
  if (!synced) return NOT_YET;
  const parts: string[] = [];
  if (along?.projects) parts.push(n(along.projects, "project"));
  if (along?.routes) parts.push(n(along.routes, "route"));
  if (!parts.length) return "Your settings came along.";
  return parts.join(", ") + " and your settings came along.";
}

// --- The inviter: who joined -------------------------------------------------

/** The computer that joined with the code shown since `since` (server time,
 * seconds): admitted here at or after it AND on this computer's roster now
 * (it puts itself there once it holds the key). Null while still waiting. */
export function joinedSince(st: FleetStatus | null | undefined, since: number): FleetAdmit | null {
  if (!st) return null;
  const live = new Set((st.members || []).map((m) => m.key));
  const hit = (st.admitted || [])
    .filter((a) => a.at >= since - 1 && live.has(a.device))
    .sort((a, b) => b.at - a.at)[0];
  return hit || null;
}

/** The other MindFlocks this computer could join with a code now (the
 * backend's join_flock.joinable): answering, not in this group, new enough. */
export function joinable(candidates: FleetCandidate[]): FleetCandidate[] {
  return candidates.filter((c) => c.reachable && !c.member && (c.fleet_proto || 0) >= 1);
}
