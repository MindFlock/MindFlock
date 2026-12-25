/** What a What's new feature's "Show me" does: `action.run` in
 * whatsNew/releases.ts names one of these. Each goes through an existing
 * helper (the view switch, the Sky's guide, the Behaviors focus, Settings);
 * an id not in this table draws no button (lib/whatsNew knownAction). */

import { setView } from "../../lib/viewMode";
import { openBehaviors } from "../../lib/behaviorsFocus";
import { openSettings } from "../../lib/openSettings";
import { useUi } from "../../state/store";
import { openSkyGuide } from "../flights/SkyGuide";
import { openRecentlySent } from "../omnibox/placer";

export const WHATS_NEW_ACTIONS: Record<string, () => void> = {
  /** The Sky view. */
  sky: () => setView("sky"),
  /** Was the Sky's tour (0.x release notes name it); tours are gone
   * (SPEC §10.3), so it opens the Sky's guide. */
  "sky-tour": () => {
    setView("sky");
    openSkyGuide();
  },
  /** The Sky's long-form guide. */
  "sky-guide": () => {
    setView("sky");
    openSkyGuide();
  },
  /** The shelf of saved routes on the Sky. */
  "saved-routes": () => useUi.getState().showFlyways(),
  /** The Behaviors board on the Sky. */
  behaviors: () => openBehaviors({ board: true }),
  intake: () => useUi.getState().openDialogFor("intake"),
  schedule: () => useUi.getState().openDialogFor("schedule"),
  /** The idea backlog. */
  ideas: () => useUi.getState().openDialogFor("ideas"),
  /** 0.24's one box for every session: now the top box, on what was sent
   * (the id stays: 0.24's release notes name it). */
  router: () => openRecentlySent(),
  settings: () => openSettings(),
  /** Settings → Coding agents (which agent CLIs a session can run). */
  agents: () => openSettings("coding"),
};

export function isKnownAction(id: string): boolean {
  return Object.prototype.hasOwnProperty.call(WHATS_NEW_ACTIONS, id);
}

/** Run an action by id; an unknown id does nothing. */
export function runWhatsNewAction(id: string): void {
  if (isKnownAction(id)) WHATS_NEW_ACTIONS[id]();
}
