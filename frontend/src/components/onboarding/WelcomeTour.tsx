/** The welcome card, opened by hand (a replay): the picture in one breath
 * (docs/vocabulary.md), in two layers: a plain lead anyone reads (MindFlock
 * runs AI agents for you, several at once), then the precise model (a
 * session is one agent on its own branch — its own copy of the code; its
 * route is the steps until it is merged; the Overview shows every route and
 * what needs you), the three-part sketch of it (VisionPicture: session → route → Needs
 * you), and one button. "Let's go" hands over to the Welcome tour
 * (lib/tours/welcome.ts): three coach marks over the Get set up checklist,
 * the three steps to a first session. Skip, Esc and the backdrop just close
 * it.
 *
 * Every exit marks it seen (the synced `welcome_tour` pref, on every device),
 * so it never comes back by itself — there is no button here that leaves it
 * half-finished and re-armed. It used to be five slides describing a grid,
 * shipping and Intake that weren't on screen yet, over the checklist that
 * was the actual path; those surfaces now have their own tours, from the
 * "?" in each dialog's header. The picture alone is reopenable from
 * Settings → General → Help → How MindFlock works (./HowItWorks).
 *
 * It no longer opens by itself. A first run's one surface is the first-run
 * card (components/firstrun, SPEC §10.3), which marks this welcome seen when
 * it closes, so an updater who saw it on 0.x and a newcomer who finished or
 * skipped the card are told apart from someone on their very first launch.
 * It opens only when asked: the palette ("Replay welcome tour"), the ? sheet
 * and Settings → General → Tours. */

import { useEffect, useState } from "react";
import { useUi } from "../../state/store";
import { isReleaseVersion, laterVersion } from "../../lib/whatsNew";
import { readLocalSeen, saveSeen, useWhatsNew } from "../whatsNew/seen";
import { Modal } from "../Modal";
import { findTarget } from "./CoachTour";
import { VISION_BREATH } from "../../lib/onboarding";
import { VisionPicture } from "./VisionPicture";
import "./WelcomeTour.css";

/** The card's words (pinned by the tests): the picture in one breath — its
 * first sentence as the lead, the rest as one paragraph — then what happens
 * next. */
export const WELCOME_TITLE = "Welcome to MindFlock";
export const WELCOME_LINES = [
  VISION_BREATH[0],
  VISION_BREATH.slice(1).join(" "),
  "Three steps and your first agent is running.",
];

/** "Let's go": the Welcome tour over the checklist. On the empty grid the
 * checklist is already there; anywhere else (a replay with sessions open) the
 * Setup dialog brings it up first. */
export function startWelcomeTour(): void {
  const ui = useUi.getState();
  if (typeof document !== "undefined" && !findTarget(document, ".setup-checklist")) ui.openDialogFor("setup");
  ui.openCoachTour("welcome");
}

/** The brand mark, painted with the current accent via CSS mask. */
function Logo() {
  return <div className="wt-logo" role="img" aria-label="MindFlock" />;
}

/** The What's new version a newcomer's first welcome settles on: the
 * version they just installed (never lower than one already seen), so What's
 * new doesn't then list every release up to it as news. `null` = nothing to
 * record (a source tree, or the version isn't known). */
export function newcomerSeen(running: string | null | undefined, seen: string | null | undefined): string | null {
  return isReleaseVersion(running) ? laterVersion(running, seen) : null;
}

/** Record that a newcomer has nothing new to read (see newcomerSeen). Why it
 * is needed: What's new decides once GET /api/doctor gives it the running
 * version, which on a first launch takes seconds — and by then the welcome
 * has usually been closed, which makes What's new read the person as someone
 * who used MindFlock before and pop the whole 0.11–0.12 changelog over the
 * Get set up checklist. The first-run card's gate calls it when the card
 * closes (components/firstrun/FirstRunGate). */
export function settleWhatsNewForNewcomer(running: string | null | undefined): void {
  const seen = newcomerSeen(running, laterVersion(useWhatsNew.getState().seen, readLocalSeen()));
  if (!seen) return;
  saveSeen(seen);
  useWhatsNew.setState({ seen });
}

/** Seen once it is CLOSED, by any exit (Let's go, Skip, Esc, the backdrop):
 * a replay marks the synced pref too, on every device. */
function useSeenOnClose() {
  const open = useUi((s) => s.tourOpen);
  const [wasOpen, setWasOpen] = useState(false);
  useEffect(() => {
    if (open) setWasOpen(true);
    else if (wasOpen) {
      setWasOpen(false);
      useUi.getState().markWelcomeTourSeen();
    }
  }, [open, wasOpen]);
}

export function WelcomeTour() {
  useSeenOnClose();
  const open = useUi((s) => s.tourOpen);
  // Hidden (not closed) while a setup dialog is up over it: .modal carries no
  // z-index and this renders last in App.tsx, so it would paint on top of
  // Settings, Flights (Intake) or the Setup checklist opened from elsewhere.
  const covered = useUi((s) => s.openDialog === "settings" || s.openDialog === "intake" || s.openDialog === "setup");
  const finishTour = useUi((s) => s.finishTour);
  if (!open || covered) return null;

  const letsGo = () => {
    finishTour();
    startWelcomeTour();
  };

  return (
    <Modal id="welcome-tour" role="dialog" aria-modal="true" aria-labelledby="wt-title" onClose={finishTour}>
      <div className="wt-card">
        <button type="button" className="btn btn-ghost btn-sm wt-skip" onClick={finishTour}>
          Skip
        </button>
        <div className="wt-content">
          <div className="wt-head">
            <Logo />
            <h2 className="wt-title" id="wt-title">
              {WELCOME_TITLE}
            </h2>
          </div>
          <p className="wt-body wt-lead">
            <b>{WELCOME_LINES[0]}</b>
          </p>
          <VisionPicture />
          {WELCOME_LINES.slice(1).map((line) => (
            <p key={line} className="wt-body">
              {line}
            </p>
          ))}
        </div>
        <div className="wt-foot">
          {/* autoFocus: Enter is "Let's go", the one thing to do here. */}
          <button type="button" className="btn btn-primary wt-go" autoFocus onClick={letsGo}>
            Let's go
          </button>
        </div>
      </div>
    </Modal>
  );
}
