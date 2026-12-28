/** New's account chip when the person picked no account (T-116, SPEC §13.2):
 * the account the server would start this agent on, "next with room".
 *
 * GET /api/settings/auth-profiles carries `next_with_room`, by agent, for
 * each agent with a pool of two or more accounts
 * (core.session_create.next_with_room_all). New preselects that pick: the
 * chip reads "Next with room (Work)", its tooltip says why, and a start
 * sends that account, so what the chip says is what starts. An account the
 * person picked always wins; one account, or no pick for the agent, leaves
 * the chip and the start exactly as before. */

import type { AuthProfile, AuthProfilesResponse } from "../api/types";

/** One agent's pick, as the server names it. `why` is "" when the start
 * stays on the default account; else "limit", "early" or "kept". */
export interface RoomPick {
  profile_id: string;
  label: string;
  from: string;
  why: string;
}

/** The server's pick for `agent`, or null: no pick for it, a pool of fewer
 * than two accounts, or a malformed entry. */
export function roomPickFor(resp: (AuthProfilesResponse & { next_with_room?: Record<string, RoomPick> }) | null | undefined, agent: string): RoomPick | null {
  if (!resp || (resp.profiles || []).length < 2) return null;
  const p = resp.next_with_room?.[agent];
  if (!p || typeof p.profile_id !== "string" || !p.profile_id) return null;
  return p;
}

/** The chip's words: "Work · has room", the account's name first so a
 * narrow chip never cuts it (judge 7 newcomer saw "The account with room:
 * Pers…"; before that "Next with room (Work)" was read twice by judge 5).
 * Why it was picked is the tooltip. */
export function roomLabel(p: RoomPick): string {
  return (p.label || p.profile_id) + " · has room";
}

/** The chip's tooltip: why this account, in words. */
export function roomWhy(p: RoomPick): string {
  const to = p.label || p.profile_id;
  const from = p.from || "the default account";
  switch (p.why) {
    case "":
      return to + " has room, so it starts there.";
    case "limit":
      return from + " is at its limit, so it starts on " + to + ".";
    case "early":
      return from + " has used most of its 5-hour window, so it starts on " + to + ".";
    case "kept":
      return from + " is kept for sessions you start, so it starts on " + to + ".";
    default:
      return p.why + ": it starts on " + to + ".";
  }
}

/** The tooltip the chip has always had. */
export const ACCOUNT_TITLE = "Which account it runs on: the next one with room unless you pick one. Settings › Accounts & limits";

/** The account chip's face: its words, its tooltip and the "now …" detail of
 * its "The next one with room" row. A person's pick always wins; with no
 * pick and a server pick it reads "Next with room (Work)" with why in the
 * tooltip; else exactly as it always read. */
export function accountFace(
  profs: AuthProfile[],
  defaultId: string | undefined,
  picked: string,
  pick: RoomPick | null
): { label: string; title: string; nowOn: string } {
  const def = profs.find((p) => p.id === defaultId);
  const mine = profs.find((p) => p.id === picked);
  const room = !picked && pick ? pick : null;
  if (room) return { label: roomLabel(room), title: roomWhy(room), nowOn: room.label || room.profile_id };
  const label = "@" + (mine ? mine.label || mine.id : picked === "default" ? "CLI's own login" : def ? def.label || def.id : "The account with room");
  return { label, title: ACCOUNT_TITLE, nowOn: def ? def.label || def.id : "" };
}

/** The account several sessions from several lines start on: the person's
 * pick, else the account the server picks for one person's start. The
 * server asks the second start onward as automatic starts, which may walk
 * past an account kept for sessions you start; sending one start's pick
 * keeps every line on the account New showed. One start sends no account
 * when none is picked: the server makes this same pick itself. */
export function batchProfile(picked: string, roomId: string): string {
  return picked || roomId || "";
}

/** The account the session runs as, for the Model picker: the person's
 * pick, else the server's pick, else "" (the app default). */
export function shownProfile(picked: string, pick: RoomPick | null): string {
  return picked || (pick ? pick.profile_id : "");
}
