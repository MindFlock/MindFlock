/** The one welcome (SPEC §10.1, the landing row; §10.3; decision 83): a card
 * in the corner, the place and shape of an ask, after the first session
 * starts.
 *
 *   [logo] Your first bird is flying                               [×]
 *   Claude Code is working on health-endpoint. Keep working: Needs you
 *   tells you when it wants you.
 *                                   Got it   [Show me around (1 min)]
 *   ─────────────────────────────────────────────────────────────────
 *   This is the only tour. Every page has “About this page” …
 *
 * It never takes the keyboard: nothing in it is focused when it appears, it
 * has no focus trap and no global keys, so typing stays where it was. Esc
 * closes it only while focus is inside it. "Show me around (1 min)" is the
 * only tour (lib/tours/welcome.ts: About this page, Needs you, + New; Esc
 * ends it).
 *
 * Opened by the first-run card's Start (components/firstrun/StepTask
 * `showWelcome({ agent, title })`), and after that only when asked for:
 * Settings › General › Help "Show the welcome again", the palette and the
 * shortcuts sheet (the store's `openTour`). Asked for later, it speaks of the
 * focused session (else the first on the rail), or, with none, says what MindFlock does.
 * Nothing else opens by itself. The open flag is the store's `tourOpen`; every
 * close marks the welcome seen (synced pref `welcome_tour`). The card Start
 * opened stays until it is answered: a reload is not an answer, so it comes
 * back (`mf_welcome_pending`, this browser's), and Help › Show me around
 * starts the tour at any time (first-time judge, finding 10). Not drawn on a
 * phone-sized window (under 600 px), where the corner is the whole screen. */

import { useEffect, useState, type KeyboardEvent } from "react";
import { create } from "zustand";
import { useUi } from "../../state/store";
import { useInstances } from "../../state/queries";
import { agentName } from "../../lib/agentNames";
import { isReleaseVersion, laterVersion } from "../../lib/whatsNew";
import { seenFloor } from "../../lib/whatMoved";
import { FIRST_RUN_WELCOME_LINE } from "../../lib/onboarding";
import { readLocalSeen, saveSeen, useWhatsNew } from "../whatsNew/seen";
import { Button } from "../ui/Button";
import "./WelcomeTour.css";

// --- The words (exact copy, SPEC §10.1) ------------------------------------

export const BIRD_TITLE = "Your first bird is flying";
export const GOT_IT = "Got it";
export const SHOW_ME_AROUND = "Show me around (1 min)";
export const ONLY_TOUR = "Help › Show me around starts this tour again. Every page has “About this page” at the right end of the lower bar.";
export const SHOW_WELCOME_AGAIN = "Show the welcome again";

/** The card's line for a session: who is working on what. */
export function landingLine(agent: string, title: string): string {
  return `${agent} is working on ${title}. Keep working: Needs you tells you when it wants you.`;
}

/** The card's line with no session to name. */
export const NO_SESSION_LINE = FIRST_RUN_WELCOME_LINE + " Needs you tells you when it wants you.";

// --- What it speaks of ---------------------------------------------------------

/** The session the card names: the one Start just made, when it says so. */
interface WelcomeAbout {
  agent: string;
  title: string;
}
const useWelcomeAbout = create<{ about: WelcomeAbout | null }>(() => ({ about: null }));

/** Show the one welcome card: from Start with the new session, or asked for
 * again (no argument: it names the focused session). Ends any coach tour. */
export function showWelcome(about?: WelcomeAbout): void {
  useWelcomeAbout.setState({ about: about ?? null });
  // Start's card waits for its answer across a reload; one asked for
  // again is only for now.
  if (about) setPending(about);
  const ui = useUi.getState();
  if (ui.coachTour) ui.closeCoachTour();
  ui.openTour();
}

/** "Show me around (1 min)": the card goes, the one tour starts. */
export function showMeAround(): void {
  const ui = useUi.getState();
  ui.finishTour();
  ui.openCoachTour("welcome");
}

/** The line for a session pick (pure, for the tests): the session Start made,
 * else the focused one, else the first on the rail; none → what MindFlock
 * does. */
export function welcomeLine(about: WelcomeAbout | null, sessions: readonly { title: string; program?: string }[], focused: string | null): string {
  if (about) return landingLine(about.agent, about.title);
  const s = sessions.find((i) => i.title === focused) || sessions[0];
  return s ? landingLine(agentName(s.program || ""), s.title) : NO_SESSION_LINE;
}

// --- What's new for a newcomer (kept from the old welcome) --------------------

/** The What's new version a newcomer's first welcome settles on: the
 * version they just installed (never lower than one already seen, nor than
 * 1.0.0: a 0.x seen version is how What moved knows somebody updating from
 * 0.x, lib/whatMoved seenFloor), so What's new doesn't then list every
 * release up to it as news. `null` = nothing to record (a source tree, or the
 * version isn't known). */
export function newcomerSeen(running: string | null | undefined, seen: string | null | undefined): string | null {
  return isReleaseVersion(running) ? seenFloor(running, seen) : null;
}

/** Record that a newcomer has nothing new to read (see newcomerSeen). What's
 * new decides once GET /api/doctor gives it the running version, which on a
 * first launch takes seconds — by then the first-run card has usually closed,
 * which would make What's new read the person as someone who used MindFlock
 * before and pop the whole changelog. The first-run card's gate calls it when
 * the card closes (components/firstrun/FirstRunGate). */
export function settleWhatsNewForNewcomer(running: string | null | undefined): void {
  const seen = newcomerSeen(running, laterVersion(useWhatsNew.getState().seen, readLocalSeen()));
  if (!seen) return;
  saveSeen(seen);
  useWhatsNew.setState({ seen });
}

// --- Waiting for its answer ------------------------------------------------------

/** This browser's note that Start's card is shown and not yet answered. */
export const PENDING_KEY = "mf_welcome_pending";

function setPending(about: WelcomeAbout): void {
  try {
    localStorage.setItem(PENDING_KEY, JSON.stringify(about));
  } catch {
    /* private mode: the card is only for this page */
  }
}

/** Start's card, when it was shown and never answered (a reload, a crash). */
export function pendingWelcome(): WelcomeAbout | null {
  try {
    const raw = localStorage.getItem(PENDING_KEY);
    if (!raw) return null;
    const v = JSON.parse(raw) as Partial<WelcomeAbout>;
    return typeof v?.agent === "string" && typeof v?.title === "string" ? { agent: v.agent, title: v.title } : null;
  } catch {
    return null;
  }
}

export function clearPending(): void {
  try {
    localStorage.removeItem(PENDING_KEY);
  } catch {
    /* nothing kept */
  }
}

// --- The card ------------------------------------------------------------------

/** Seen once it is CLOSED, by any exit (Got it, ×, Show me around, Esc): that
 * is its answer, so it no longer waits. */
function useSeenOnClose() {
  const open = useUi((s) => s.tourOpen);
  const [wasOpen, setWasOpen] = useState(false);
  useEffect(() => {
    if (open) setWasOpen(true);
    else if (wasOpen) {
      setWasOpen(false);
      clearPending();
      useUi.getState().markWelcomeTourSeen();
    }
  }, [open, wasOpen]);
}

/** Back after a reload: Start's card, when it was never answered. */
function useBackUnanswered() {
  useEffect(() => {
    const about = pendingWelcome();
    if (!about) return;
    if (useUi.getState().welcomeTourSeen) {
      clearPending();
      return;
    }
    if (!useUi.getState().tourOpen) showWelcome(about);
  }, []);
}

export function WelcomeTour() {
  useSeenOnClose();
  useBackUnanswered();
  const open = useUi((s) => s.tourOpen);
  if (!open) return null;
  return <LiveWelcomeCard />;
}

/** The card with its line from the live state. */
function LiveWelcomeCard() {
  const about = useWelcomeAbout((s) => s.about);
  const focused = useUi((s) => s.focused);
  const { data } = useInstances();
  return <WelcomeCard line={welcomeLine(about, (data || []).filter((i) => !i.device), focused)} />;
}

/** The card itself, given its line. Every button closes it (the store's
 * `finishTour`); Show me around then starts the one tour. */
export function WelcomeCard({ line }: { line: string }) {
  const finishTour = () => useUi.getState().finishTour();
  // Esc closes it only from inside: the card never listens to the page.
  const onKeyDown = (e: KeyboardEvent<HTMLElement>) => {
    if (e.key !== "Escape") return;
    e.stopPropagation();
    finishTour();
  };
  return (
    <aside className="welcome-corner" id="welcome-corner" role="group" aria-label="Welcome" onKeyDown={onKeyDown}>
      <div className="wc-head">
        <span className="wc-logo" aria-hidden="true" />
        <b className="wc-title">{BIRD_TITLE}</b>
        <Button variant="quiet" size="sm" icon="x" className="wc-x" aria-label="Close" title="Close" onClick={finishTour} />
      </div>
      <p className="wc-line">{line}</p>
      <div className="wc-acts">
        <Button size="sm" className="wc-got" onClick={finishTour}>
          {GOT_IT}
        </Button>
        <Button variant="primary" size="sm" className="wc-tour" onClick={showMeAround}>
          {SHOW_ME_AROUND}
        </Button>
      </div>
      <p className="wc-foot">{ONLY_TOUR}</p>
    </aside>
  );
}
