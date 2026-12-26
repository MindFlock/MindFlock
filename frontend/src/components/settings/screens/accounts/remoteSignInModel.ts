/** Accounts on your other computers (SPEC §13.2, OD-28): the words and the
 * decisions behind RemoteSignIn.tsx, kept pure so vitest can check them.
 *
 * A Claude Code account is added ON another of your computers from here: its
 * sign-in runs there and only its terminal shows here
 * (backend/web/core/remote_login.py). A computer that cannot take one (an
 * older MindFlock) says "Open <name>'s settings", as before. */

import type { Device } from "../../../../api/types";

/** Your other computers, as the accounts screen lists them: members of your
 * flock that say so themselves. */
export function otherComputers(devices: readonly Device[]): Device[] {
  return devices.filter((d) => d.member && d.same_fleet);
}

/** A computer's name as people read it. */
export function computerName(d: Pick<Device, "host" | "device">): string {
  return d.host || d.device;
}

export type ComputerLine = { kind: "add" } | { kind: "older" | "away"; text: string };

/** What a computer's row offers: Add an account, or why not. */
export function computerLine(d: Device): ComputerLine {
  const name = computerName(d);
  if (!d.reachable) return { kind: "away", text: name + " isn't connected right now." };
  if (d.remote_login) return { kind: "add" };
  return { kind: "older", text: "Open " + name + "'s settings to add an account there." };
}

/** "15 min", "1 min". */
function minutes(seconds: number): string {
  return Math.max(1, Math.ceil(seconds / 60)) + " min";
}

/** The status line while the sign-in is open. */
export function waitLine(name: string, leftSeconds: number): string {
  return "Waiting for you to sign in on " + name + ". It ends by itself in " + minutes(leftSeconds) + ".";
}

/** What the server says about one sign-in (GET /api/remote-login/{ref}). */
export interface RemoteSignInState {
  ref: string;
  device: string;
  name: string;
  label: string;
  agent: string;
  state: "open" | "signed_in" | "ended";
  reason: string;
  left: number;
  /** Set once it is over: what happened, in a sentence. */
  text?: string;
}

/** The terminal's socket for one sign-in. */
export function remoteTerminalPath(ref: string): string {
  return "/api/remote-login/" + encodeURIComponent(ref) + "/terminal";
}
