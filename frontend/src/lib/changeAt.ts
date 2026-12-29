/** Where an answer to a question no agent asked is changed afterwards
 * (newcomer judge 10, finding 7: a No on "Can mac-mini take sessions…" had
 * no way back. Z said "tell the agent something", with no agent there, and
 * its row in Your answers had no Open). By the card's kind, as the answer
 * record keeps it (backend core/needs_you): the place its own No line names.
 * Your answers' row offers "Change this"; Z says where. */

import type { SettingsScreen } from "./openSettings";

export interface ChangePlace {
  /** The place, as the screen says it: "Settings › Your computers". */
  where: string;
  /** The Settings screen that holds the switch. */
  screen: SettingsScreen;
}

const PLACES: Readonly<Record<string, ChangePlace>> = {
  // core/placement takes_cards: "Can take sessions", under Move them to.
  device_takes: { where: "Settings › Your computers", screen: "devices" },
  // providers/profile_home: sharing one history across accounts.
  share_history: { where: "Settings › Connections", screen: "connections" },
};

/** Where an answer of this kind is changed, or null (an agent's question:
 * tell the agent something instead). Pure. */
export function changeAt(kind: string | null | undefined): ChangePlace | null {
  return PLACES[String(kind || "")] || null;
}

/** The row's button and Z's action. */
export const CHANGE_THIS = "Change this";

/** What Z says after such an answer: where to change it, short enough that
 * the place is not cut off in the toast beside its Change this. Pure. */
export function changeLine(p: ChangePlace): string {
  return "To change it: " + p.where;
}
