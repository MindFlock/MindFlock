/** Whether the first-run card is on screen. The card (./FirstRun, with its
 * steps) loads on first open, in the one chunk of pages that do
 * (lazyPages.ts, which says why there is only one).
 *
 * The card replaces, on a first run, the Setup modal, the welcome card and
 * the coach tour over the checklist (SPEC §10.3): while it is due the Setup
 * modal is closed if something opened it (the desktop app's `?setup=1`).
 *
 * Where the person is lives on the server (`general.setup.first_run`, POST
 * /api/setup/first-run), so quitting on step 2 opens step 2 again, in the
 * desktop app and in a browser alike. Closing it, by Start or by Skip setup /
 * Esc, is for good: it also marks the welcome seen (the synced pref, so no
 * other device of theirs opens a welcome either) and settles What's new, so
 * a newcomer is not handed every past release as news. It also turns Birds
 * on the Canvas on for the new install (decision 15): an updater never sees
 * this card, so they keep their own setting. */

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import { usePagesChunk } from "../../lib/pagesChunk";
import type { SetupStatus } from "../../api/types";
import { takeFirstRunHandoff } from "../../lib/firstRunHandoff";
import { useJoinHold } from "./JoinFlock";
import { firstRunDue, type FirstRunPlace, type FirstRunStep } from "../../lib/onboarding";
import { firstPrefsPull } from "../../lib/prefsSync";
import { queryClient, useConfig, useDoctor, useInstances } from "../../state/queries";
import { useUi } from "../../state/store";
import { settleWhatsNewForNewcomer } from "../onboarding/WelcomeTour";
import { SETUP_KEY, useSetup } from "../setup/useSetup";

/* The card itself loads on first open, with the other pages that do
 * (lazyPages.ts, lib/pagesChunk): an updater never fetches it. */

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


/** How the card closed: Start began the first session, or Skip setup / Esc. */
export type FirstRunExit = "done" | "skipped";

/** The saves still on their way, oldest first: each waits for the one
 * before it, so a Continue and a quick Esc after it reach the server in that
 * order (sent side by side, the step could land last and reopen the card). */
let saving: Promise<void> = Promise.resolve();

/** Tell the server where the card is (or that it closed), and keep the
 * cached GET /api/setup in step so a re-render reads the same place. A
 * refusal or an unreachable server costs only the resume. */
export function saveFirstRun(body: { step?: number; done?: boolean; skipped?: boolean }): Promise<void> {
  saving = saving.then(async () => {
    try {
      const r = await api<{ first_run: FirstRunPlace }>("/api/setup/first-run", { json: body });
      queryClient.setQueryData<SetupStatus | undefined>(SETUP_KEY, (old) =>
        old ? { ...old, first_run: r.first_run } : old
      );
    } catch {
      /* the card goes on; only the resume is lost */
    }
  });
  return saving;
}

/** The answer of the first settings pull: until then "seen on another device"
 * is not known, and nothing may open. */
function usePrefsPulled(): boolean {
  const [pulled, setPulled] = useState(false);
  useEffect(() => {
    let live = true;
    void firstPrefsPull.then(() => live && setPulled(true));
    return () => {
      live = false;
    };
  }, []);
  return pulled;
}

export function FirstRunGate() {
  const { data: config } = useConfig();
  const { data: instances } = useInstances();
  // GET /api/setup only where a first run is possible: a veteran's page
  // never asks (the server's onboarded flag says so first).
  const maybe = config?.onboarded === false && !config?.guest;
  const { data: status, isSuccess } = useSetup(maybe);
  const welcomeSeen = useUi((s) => s.welcomeTourSeen);
  const pulled = usePrefsPulled();
  const due = firstRunDue({
    welcomeSeen: pulled ? welcomeSeen : null,
    sessions: instances ? instances.length : -1,
    place: status?.first_run,
    statusLoaded: isSuccess,
    onboarded: config?.onboarded,
    guest: !!config?.guest,
  });
  const [closed, setClosed] = useState<FirstRunExit | null>(null);
  // Join your flock holds the card while it is on screen: joining brings the
  // other computer's sessions, which would end the first run mid-join.
  const holding = useJoinHold();
  const open = (due === true || holding) && closed === null;
  // The desktop app's own step 1 ran before this page existed (T-081): open
  // on its step, or not at all after its Skip setup.
  const [handoff] = useState(() => takeFirstRunHandoff());

  // The card is the first run's one surface: no Setup modal over or under it.
  const setupOpen = useUi((s) => s.openDialog === "setup");
  useEffect(() => {
    if (open && setupOpen) useUi.getState().closeDialog();
  }, [open, setupOpen]);

  // Closed: a newcomer has nothing new to read in What's new, recorded once
  // the running version is known.
  const version = useDoctor({ enabled: closed !== null }).data?.version;
  useEffect(() => {
    if (closed === null || version === undefined) return;
    settleWhatsNewForNewcomer(version);
  }, [closed, version]);

  const onStep = useCallback((step: FirstRunStep) => {
    void saveFirstRun({ step });
  }, []);
  const onClose = useCallback((how: FirstRunExit) => {
    setClosed(how);
    useUi.getState().markWelcomeTourSeen();
    birdsOnForNewInstall();
    void saveFirstRun(how === "done" ? { done: true } : { skipped: true });
  }, []);

  const handedOver = useRef(false);
  const stored = status?.first_run?.step ?? 1;
  useEffect(() => {
    if (!open || handedOver.current) return;
    handedOver.current = true;
    if (handoff.skipped) onClose("skipped");
    else if (handoff.step && handoff.step > stored) void saveFirstRun({ step: handoff.step });
  }, [open, handoff, stored, onClose]);

  const showing = open && !!status?.first_run && !handoff.skipped;
  const pages = usePagesChunk(showing);
  if (!showing || !status?.first_run) return null;
  if (!pages) return null; // the chunk is on its way (lib/pagesChunk)
  const { FirstRun } = pages;
  return <FirstRun initialStep={Math.max(status.first_run.step, handoff.step ?? 1)} onStep={onStep} onClose={onClose} />;
}
