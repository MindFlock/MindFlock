/** Pure helpers for an account's "shares with your real home" line (Settings →
 * Accounts). Kept out of the component so vitest (node, no DOM) can pin the
 * wording. */

import type { AccountHome } from "../../api/types";

export interface HomeSummary {
  /** Labels already shared with the real home. */
  shared: string[];
  /** Labels set up at the account's next start or sign-in. */
  pending: string[];
  /** Labels the account keeps as its own. */
  own: string[];
}

const SHARED = new Set(["linked", "copied", "synced", "merged", "imported"]);

/** Group an account's entries for display. History entries are left out:
 * the history checkbox speaks for them. */
export function homeSummary(home: AccountHome | undefined): HomeSummary {
  const out: HomeSummary = { shared: [], pending: [], own: [] };
  for (const e of home?.entries || []) {
    if (e.kind === "history") continue;
    const label = e.label || e.name;
    if (SHARED.has(e.state)) out.shared.push(label);
    else if (e.state === "pending") out.pending.push(label);
    else if (e.state === "own") out.own.push(label);
  }
  return out;
}

/** The copied-login warning, or "" when the login is this account's alone. */
export function copiedLoginWarning(home: AccountHome | undefined): string {
  const others = home?.copied_login_with || [];
  if (!others.length) return "";
  return `This profile shares a login with ${others.join(" and ")}; signing in again fixes it.`;
}

/** The real home as the person knows it ("~/.claude"), from the absolute path. */
export function shortHome(home: AccountHome | undefined): string {
  if (home?.provider === "codex") return "~/.codex";
  if (home?.provider === "claude") return "~/.claude";
  return home?.real_home || "your own login";
}

export const LIMIT_SWAP_LABELS: Record<string, string> = {
  off: "Do nothing (wait for the limit to reset)",
  ask: "Offer to move it to an account with room",
  auto: "Move it to an account with room",
};
