/** The first run on a new install. There is no card to get through: Home is
 * the first screen and its box is the way in; what is still missing is ONE
 * line above the box (./StartLine, GET /api/first-start). This gate keeps
 * what is left around it:
 *
 *   - Join your flock: the card (./FirstRun) opens straight on the code when
 *     Home's line asks for it ("MindFlock is already on mac-mini. · Join it",
 *     ./joinOpen), and for nothing else;
 *   - the desktop app's own step 1 ran before this page existed (T-081): the
 *     agent picked there becomes the default here;
 *   - a newcomer, once: the welcome counts as seen (the synced pref, so no
 *     other device of theirs opens one either), What's new is settled (a
 *     newcomer is not handed every past release as news) and Birds on the
 *     Canvas is on for the new install (decision 15). Someone updating from
 *     0.24 never gets here: the server's onboarded flag says so first.
 *
 * POST /api/setup/first-run (where a card was) stays on the server for the
 * desktop app; this page never calls it. */

import { useCallback, useEffect, useRef, useState } from "react";
import { usePagesChunk } from "../../lib/pagesChunk";
import { takeFirstRunHandoff } from "../../lib/firstRunHandoff";
import { firstPrefsPull } from "../../lib/prefsSync";
import { useConfig, useDoctor } from "../../state/queries";
import { useUi } from "../../state/store";
import { settleWhatsNewForNewcomer } from "../onboarding/WelcomeTour";
import { chooseSetupAgent } from "../setup/useSetup";
import { useJoinHold } from "./JoinFlock";
import { closeJoinFlock, useJoinAsked } from "./joinOpen";

/** The Canvas's flock key (state/store `skyBirds`). */
const SKY_FLOCK_KEY = "mf_sky_flock";

/** Birds on the Canvas, on by default for a new install (decision 15): the
 * first run is the one sign of a new install, and a choice already made in
 * this browser (the key is there) always wins. */
export function birdsOnForNewInstall(): void {
  let chosen = true;
  try {
    chosen = localStorage.getItem(SKY_FLOCK_KEY) !== null;
  } catch {
    /* storage blocked: leave the setting alone */
  }
  if (!chosen) useUi.getState().setSkyBirds(true);
}

/** How the card closed: joined, or Back / Esc. */
export type FirstRunExit = "done" | "skipped";

/** A new install's one-time settling: the welcome seen, birds on, and What's
 * new settled once the running version is known. */
function useNewcomer(newcomer: boolean): void {
  const done = useRef(false);
  const version = useDoctor({ enabled: newcomer }).data?.version;
  useEffect(() => {
    if (!newcomer || done.current) return;
    done.current = true;
    // After the first settings pull, so the synced flag it sets is not
    // overwritten by the answer still on its way.
    void firstPrefsPull.then(() => {
      useUi.getState().markWelcomeTourSeen();
      birdsOnForNewInstall();
    });
  }, [newcomer]);
  useEffect(() => {
    if (newcomer && version !== undefined) settleWhatsNewForNewcomer(version);
  }, [newcomer, version]);
}

export function FirstRunGate() {
  const { data: config } = useConfig();
  const newcomer = config?.onboarded === false && !config?.guest;
  useNewcomer(newcomer);

  // The desktop app's step 1 picked an agent: it is the default here too.
  const [handoff] = useState(() => takeFirstRunHandoff());
  useEffect(() => {
    if (newcomer && handoff.agent) void chooseSetupAgent(handoff.agent).catch(() => undefined);
  }, [newcomer, handoff.agent]);

  // The desktop app opens a first launch with `?setup=1` (the Setup
  // checklist): on a new install Home's line is that checklist, so the
  // modal it would open over Home is closed, once.
  const [askedSetup] = useState(() => /[?&]setup=(1|install)\b/.test(window.location.search));
  const setupOpen = useUi((s) => s.openDialog === "setup");
  const closedSetup = useRef(false);
  useEffect(() => {
    if (!askedSetup || closedSetup.current || !setupOpen || config === undefined) return;
    closedSetup.current = true;
    if (newcomer) useUi.getState().closeDialog();
  }, [askedSetup, setupOpen, newcomer, config]);

  // Join your flock holds the card while it is on screen: joining brings the
  // other computer's sessions, which would otherwise end the first run.
  const asked = useJoinAsked();
  const holding = useJoinHold();
  const open = (asked || holding) && !config?.guest;
  const onClose = useCallback((how: FirstRunExit) => {
    closeJoinFlock();
    if (how === "done") useUi.getState().markWelcomeTourSeen();
  }, []);

  const pages = usePagesChunk(open);
  if (!open || !pages) return null;
  const { FirstRun } = pages;
  return <FirstRun onClose={onClose} />;
}
